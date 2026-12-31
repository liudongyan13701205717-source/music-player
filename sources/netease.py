"""
网易云音乐源（匿名，无需登录）

端点（2026-12-26 实测）：
  - 搜索      GET https://music.163.com/api/search/get             ?type=1&limit=N&s=Q
  - 补封面    GET https://music.163.com/api/song/detail            ?ids=[id,id,...]   （搜索结果里没有封面，这里一次批量取）
  - 播放地址  GET https://music.163.com/api/song/enhance/player/url ?ids=[id]&br=320000

已知限制：匿名只能播约一半的歌（实测 14 首中 7 首）。fee=0（免费）与 fee=8（VIP）可播，
fee=1（付费专辑曲）返回 code=-110。调用方应先用 resolve_audio 预检再展示。
"""
import json
import os

import requests

from sources.base import SourceProvider, request_with_retry

_SEARCH_URL = "https://music.163.com/api/search/get"
_DETAIL_URL = "https://music.163.com/api/song/detail"
_PLAY_URL = "https://music.163.com/api/song/enhance/player/url"
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
_HEADERS = {"User-Agent": _UA, "Referer": "https://music.163.com/"}
_TIMEOUT = 10


def _cookie():
    """可选配置 MUSIC_NETEASE_COOKIE：不配 = 纯匿名（默认，零操作）。
    裸值（不含 '='）包装成 MUSIC_U=<值>。"""
    v = (os.environ.get("MUSIC_NETEASE_COOKIE") or "").strip()
    if not v:
        return None
    return v if "=" in v else "MUSIC_U=" + v


def _headers():
    h = dict(_HEADERS)
    cookie = _cookie()
    if cookie:
        h["Cookie"] = cookie
    return h


class NeteaseProvider(SourceProvider):
    name = "netease"
    display_name = "网易云音乐"

    # ---------------------------------------------------------------- search
    def search(self, query, limit=10, page=1):
        try:
            # 分页：网易云用 offset（page 从 1 起）
            offset = max(0, (int(page or 1) - 1) * int(limit))
            r = request_with_retry(requests.get, _SEARCH_URL,
                                   params={"type": 1, "limit": int(limit), "offset": offset, "s": query},
                                   headers=_headers(), timeout=_TIMEOUT)
            data = r.json()
        except Exception as e:  # noqa: BLE001
            print(f"[Source:netease] search error: {e}")
            return []
        if not isinstance(data, dict) or data.get("code") != 200:
            return []
        songs = ((data.get("result") or {}).get("songs")) or []
        out = []
        for s in songs[:limit]:
            item = self._normalize(s)
            if item:
                out.append(item)
        self._fill_covers(out)
        return out

    @staticmethod
    def _normalize(s):
        sid = s.get("id")
        if not sid:
            return None
        artists = [a.get("name") for a in (s.get("artists") or []) if a.get("name")]
        album = s.get("album") or {}
        duration_ms = s.get("duration") or 0
        return {
            "id": "netease_%s" % sid,
            "platform": "netease",
            "source_name": "netease",
            "title": (s.get("name") or "").strip(),
            "artist": "/".join(artists),
            "album": (album.get("name") or "").strip(),
            "duration": int(duration_ms / 1000) if duration_ms else 0,
            "cover_url": "",
            "play_url": "",
        }

    @staticmethod
    def _fill_covers(items):
        """搜索结果不含封面；用 song/detail 一次批量补齐。失败则保持为空，不影响歌曲本身。"""
        # 接口的 ids 要整数数组；拿不到整数的一律跳过
        ids = []
        for it in items:
            raw = it["id"].split("_", 1)[1] if it["id"].startswith("netease_") else ""
            if raw.isdigit():
                ids.append(int(raw))
        if not ids:
            return
        try:
            r = requests.get(_DETAIL_URL, params={"ids": json.dumps(ids)}, headers=_headers(), timeout=_TIMEOUT)
            data = r.json()
        except Exception:  # noqa: BLE001
            return
        if not isinstance(data, dict) or data.get("code") != 200:
            return
        by_id = {}
        for s in data.get("songs") or []:
            pic = ((s.get("album") or {}).get("picUrl")) or ""
            if s.get("id") and pic:
                by_id[str(s["id"])] = pic
        for it in items:
            pic = by_id.get(it["id"].split("_", 1)[1])
            if pic:
                it["cover_url"] = pic

    # ---------------------------------------------------------- resolve_audio
    def resolve_audio(self, song_id):
        """音质阶梯：有 cookie 从 999000（无损）起，匿名从 320000 起，逐级降直到拿到 url。
        地板 128k（用户约束：不提供更低的档位）。零配置：不配 cookie 行为与纯匿名一致。"""
        sid = self.strip_prefix(song_id)
        if not sid:
            return None
        brs = ["999000", "320000", "128000"] if _cookie() else ["320000", "128000"]
        ids_json = json.dumps([int(sid)] if str(sid).isdigit() else [sid])
        for br in brs:
            try:
                r = request_with_retry(requests.get, _PLAY_URL, params={"ids": ids_json, "br": br},
                                       headers=_headers(), timeout=_TIMEOUT)
                data = r.json()
            except Exception as e:  # noqa: BLE001
                print(f"[Source:netease] resolve error: {e}")
                return None
            try:
                entry = (data.get("data") or [])[0]
            except (AttributeError, IndexError, TypeError):
                return None
            if entry.get("code") == 200 and entry.get("url"):
                return entry["url"]
        return None

    # -------------------------------------------------------------- stream
    def get_stream_url(self, song_id):
        sid = self.strip_prefix(song_id)
        if not sid:
            return None
        return "/api/stream/netease?id=%s" % sid

    def proxy_headers(self):
        return dict(_HEADERS)


PROVIDER = NeteaseProvider()
