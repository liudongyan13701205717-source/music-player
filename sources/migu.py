"""
咪咕音乐源（匿名，无需登录）

端点（自 musicdl 项目 2026-12-27 实测借鉴，非官方文档）：
  - 搜索    GET https://c.musicapp.migu.cn/v1.0/content/search_all.do
  - 播放地址 GET https://c.musicapp.migu.cn/strategy/listen-url/h5/v2.4
响应可能是混淆字节流（MAGIC \\xab\\xcd\\x01 开头或 signature=1 头）：逐字节
(seed + byte - key) 还原 JSON。

约定：
  - song id 形如 ``migu_<contentId>_<copyrightId>``（resolve 需要两个 id）
  - 音质下限 128k（用户约束）：toneFlag LQ（约48k）直接跳过；HQ=320k、SQ/ZQ=flac
"""
import json
import re

import requests

from sources.base import SourceProvider, request_with_retry

_SEARCH_URL = "https://c.musicapp.migu.cn/v1.0/content/search_all.do"
_LISTEN_URL = "https://c.musicapp.migu.cn/strategy/listen-url/h5/v2.4"
_MAGIC = b"\xab\xcd\x01"
_KEY = b"Jk8qzuePiJ1qE3mDYhLQ3T73DtDoAhLP"
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
_SEARCH_HEADERS = {"User-Agent": _UA, "Accept": "application/json, text/plain, */*",
                   "Origin": "https://h5.nf.migu.cn", "Referer": "https://h5.nf.migu.cn/",
                   "ua": "Android_migu", "version": "6.8.8", "channel": "014021I", "subchannel": "014021I"}
_LISTEN_HEADERS = {"User-Agent": _UA, "Content-Type": "application/json;charset=UTF-8",
                   "birth": "h5page", "signature": "1", "Referer": "https://h5.nf.migu.cn/",
                   "ua": "Android_migu", "version": "6.8.8", "channel": "014021I", "subchannel": "014021I"}
_TIMEOUT = 10
# 音质地板：低于 128k 的 toneFlag 不提供（用户约束）；ZQ 与 SQ 同为 flac 不重复请求
_TONE_ORDER = ("SQ", "ZQ", "HQ", "PQ")
_ALLOWED_TONES = set(_TONE_ORDER)
# 搜索时缓存的音质地图：contentId → [(toneFlag, resourceType), ...]（服务重启丢失，走 fallback）
_FORMAT_CACHE = {}
_FALLBACK_FORMATS = [("HQ", "2"), ("PQ", "2")]


def _decrypt(content: bytes) -> dict:
    """咪咕混淆响应：MAGIC 头或明文 JSON 都能解。"""
    if content[:3] == _MAGIC:
        seed = content[3]
        plain = bytes((b + seed - _KEY[i % len(_KEY)]) & 0xFF for i, b in enumerate(content[4:]))
        return json.loads(plain.decode("utf-8"))
    return json.loads(content.decode("utf-8"))


class MiguProvider(SourceProvider):
    name = "migu"
    display_name = "咪咕音乐"

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _split_id(song_id):
        """migu_<contentId>_<copyrightId> / <contentId>_<copyrightId> / 裸 contentId → (contentId, copyrightId|'')"""
        raw = str(song_id).strip()
        for prefix in ("migu_",):
            if raw.startswith(prefix):
                raw = raw[len(prefix):]
        parts = raw.split("_", 1)
        if len(parts) == 2:
            return parts[0], parts[1]
        return parts[0], ""

    # ------------------------------------------------------------------ search
    def search(self, query, limit=10, page=1):
        try:
            r = request_with_retry(requests.get, _SEARCH_URL, params={
                "text": query, "pageNo": int(page or 1), "pageSize": int(limit), "isCopyright": 1, "sort": 1,
                "searchSwitch": json.dumps({"song": 1, "album": 0, "singer": 0, "tag": 0, "lyric": 0}),
            }, headers=_SEARCH_HEADERS, timeout=_TIMEOUT)
            data = r.json()
        except Exception as e:  # noqa: BLE001
            print(f"[Source:migu] search error: {e}")
            return []
        items = ((data.get("songResultData") or {}).get("result")) or []
        out = []
        for it in items[:limit]:
            if not isinstance(it, dict) or not it.get("contentId"):
                continue
            singers = ", ".join(s.get("name", "") for s in (it.get("singers") or it.get("singerList") or [])
                                if isinstance(s, dict) and s.get("name"))
            cover = None
            imgs = it.get("imgItems") or []
            if imgs and isinstance(imgs[-1], dict):
                cover = imgs[-1].get("img")
            cover = cover or it.get("img3") or it.get("img2") or it.get("img1")
            if cover and not str(cover).startswith("http"):
                cover = "https://d.musicapp.migu.cn" + str(cover)
            out.append({
                "id": "migu_%s_%s" % (it.get("contentId"), it.get("copyrightId") or ""),
                "platform": self.name,
                "title": (it.get("name") or it.get("songName") or "").strip(),
                "artist": singers,
                "duration": None,
                "cover_url": cover or "",
            })
            # 缓存该歌的可用音质档（toneFlag + resourceType 成对，resourceType 每档不同）
            fmts = []
            for f in (it.get("rateFormats") or []) + (it.get("newRateFormats") or []) + (it.get("audioFormats") or []):
                if isinstance(f, dict) and f.get("formatType") in _ALLOWED_TONES and f.get("resourceType"):
                    fmts.append((f["formatType"], f["resourceType"]))
            if fmts:
                _FORMAT_CACHE[str(it["contentId"])] = sorted(
                    set(fmts), key=lambda pair: _TONE_ORDER.index(pair[0]))
        return [s for s in out if s["title"]]

    # ----------------------------------------------------------- resolve audio
    def resolve_audio(self, song_id):
        """按搜索时缓存的音质档降级请求（SQ→ZQ→HQ→PQ，跳过 LQ）；缓存 miss 用 fallback 档。全 miss 返回 None。"""
        content_id, copyright_id = self._split_id(song_id)
        if not content_id:
            return None
        tones = _FORMAT_CACHE.get(content_id) or _FALLBACK_FORMATS
        for tone, resource_type in tones:
            try:
                r = request_with_retry(requests.get, _LISTEN_URL, params={
                    "contentId": content_id, "copyrightId": copyright_id,
                    "resourceType": resource_type, "netType": "01", "toneFlag": tone,
                    "scene": "", "lowerQualityContentId": content_id,
                }, headers=_LISTEN_HEADERS, timeout=_TIMEOUT)
                data = _decrypt(r.content)
            except Exception as e:  # noqa: BLE001
                print(f"[Source:migu] resolve error: {e}")
                return None
            url = ((data.get("data") or {}).get("url")) or ""
            if not url:
                continue
            # 直链若指到 128k 资源，尝试替换成 320k 路径（musicdl 的技巧）
            url = re.sub(r"(?<=/)MP3_128_16_Stero(?=/)", "MP3_320_16_Stero", url)
            if str(url).startswith("http"):
                return url
        return None

    # ------------------------------------------------------------------ stream
    def get_stream_url(self, song_id):
        sid = self.strip_prefix(song_id) or song_id
        if not self.resolve_audio(sid):
            return None
        return "/api/stream/migu?id=%s" % sid

    # ------------------------------------------------------------------ proxy
    def proxy_headers(self):
        return {"User-Agent": _UA, "Referer": "https://migu.cn/"}


PROVIDER = MiguProvider()
