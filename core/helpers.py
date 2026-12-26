"""核心工具库：封面补充、可播放性过滤、内存缓存、图片代理辅助、连接池复用（无Flask依赖）"""
import os
import re
import time
import copy
import logging
import threading
import ipaddress
import urllib.parse as urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed

log = logging.getLogger("core.helpers")


# ===== 全局封面补充（并发） =====
_COVER_SESSION = None
_COVER_SESSION_LOCK = threading.Lock()

def _get_cover_session():
    global _COVER_SESSION
    with _COVER_SESSION_LOCK:
        if _COVER_SESSION is None:
            import requests as _req
            s = _req.Session()
            s.headers.update({
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Referer': 'https://www.bilibili.com/'
            })
            _COVER_SESSION = s
        return _COVER_SESSION

def _fetch_one_cover(bvid):
    """获取单个B站视频的封面URL"""
    try:
        s = _get_cover_session()
        resp = s.get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", timeout=6)
        if resp.status_code == 200:
            data = resp.json()
            pic = (data.get("data") or {}).get("pic", "")
            if pic:
                return (bvid, pic)
    except Exception:
        pass
    return (bvid, "")

def enrich_covers(songs, max_workers=8):
    """并发补充歌曲列表中所有缺失的B站封面（不限数量）"""
    if not songs:
        return
    # 找出所有缺封面的bvid
    bvid_to_songs = {}
    for s in songs:
        if s.get("cover_url"):
            continue
        bvid = s.get("_bvid") or ""
        if not bvid and s.get("id", "").startswith("bilibili_"):
            bvid = s["id"].replace("bilibili_", "")
        if bvid:
            bvid_to_songs.setdefault(bvid, []).append(s)
    if not bvid_to_songs:
        return
    # 并发获取
    bvids = list(bvid_to_songs.keys())
    workers = min(max_workers, len(bvids))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(_fetch_one_cover, b): b for b in bvids}
        for fut in as_completed(futures, timeout=30):
            try:
                bvid, pic = fut.result(timeout=15)
                if pic:
                    for s in bvid_to_songs.get(bvid, []):
                        s["cover_url"] = pic
            except Exception:
                pass


# ===== 可播放性缓存与质量控制 =====
_PLAYABLE_CACHE = {}  # bvid -> {ok, ts, reason}
_PLAYABLE_OK_TTL = 6 * 3600
_PLAYABLE_BAD_TTL = 24 * 3600
_SEARCH_RESULT_CACHE = {}  # key -> {ts, results}
_SEARCH_RESULT_TTL = 300
_SEARCH_RESULT_CACHE_MAX = 100
_CHARTS_RESULT_CACHE = {}  # limit -> {ts, songs}
_CHARTS_RESULT_TTL = 180
_CHARTS_RESULT_CACHE_MAX = 50

def _cache_trim(cache, max_entries, ttl):
    now = time.time()
    keys = list(cache.keys())
    for k in keys:
        entry = cache.get(k)
        if entry and now - entry.get("ts", 0) > ttl:
            del cache[k]
    if len(cache) > max_entries:
        sorted_keys = sorted(cache.keys(), key=lambda k: cache[k].get("ts", 0))
        for k in sorted_keys[:len(cache) - max_entries]:
            del cache[k]

def _normalize_bvid(song):
    """从歌曲对象提取纯BVID。"""
    sid = str((song or {}).get("_bvid") or (song or {}).get("id") or "").strip()
    if sid.startswith("bilibili_"):
        sid = sid.replace("bilibili_", "", 1)
    return sid

def _cache_get_playable(bvid):
    item = _PLAYABLE_CACHE.get(bvid)
    if not item:
        return None
    ttl = _PLAYABLE_OK_TTL if item.get("ok") else _PLAYABLE_BAD_TTL
    if time.time() - item.get("ts", 0) > ttl:
        _PLAYABLE_CACHE.pop(bvid, None)
        return None
    return bool(item.get("ok"))

def _cache_set_playable(bvid, ok, reason=""):
    if not bvid:
        return
    _PLAYABLE_CACHE[bvid] = {"ok": bool(ok), "ts": time.time(), "reason": reason or ""}

def _mark_song_unplayable(bvid, reason="不可播放或已下架"):
    bvid = str(bvid or "").replace("bilibili_", "", 1)
    if bvid:
        _cache_set_playable(bvid, False, reason)
        log.info("Playable Filter: mark bad %s: %s", bvid, reason)

def _song_ref(song):
    """把歌曲对象解析为 (provider_name, 平台内ID, 完整id)；无法识别返回 None。

    识别顺序：
      1. song.id 形如 ``<provider>_<id>`` 且该 provider 已注册
      2. 否则用 song.platform 作 provider、song.id 作平台内ID（兼容不带前缀的旧数据）
    B 站结果另带 ``_bvid``，与 _normalize_bvid 的优先级一致。
    """
    song = song or {}
    from sources import get_provider

    raw = str(song.get("id") or "").strip()
    if "_" in raw:
        pname, pid = raw.split("_", 1)
        if pname and pid and get_provider(pname) is not None:
            if pname == "bilibili":
                pid = str(song.get("_bvid") or pid).replace("bilibili_", "", 1)
            return pname, pid, "%s_%s" % (pname, pid)
    pname = str(song.get("platform") or "").strip()
    p = get_provider(pname) if pname else None
    if p is not None:
        pid = p.strip_prefix(raw)
        if not pid and pname == "bilibili":
            pid = str(song.get("_bvid") or "").replace("bilibili_", "", 1)
        if pid:
            return pname, pid, "%s_%s" % (pname, pid)
    return None


def _norm_song_key(song):
    """标题+歌手归一化（去括号内容、去 -· 两侧空白、小写、压空白）。与 aggregator 的去重键保持一致。"""
    def norm(s):
        s = (s or "").lower()
        s = re.sub(r"[\(\（\[【][^\)\）\]】]*[\)\）\]】]", "", s)
        s = re.sub(r"\s*[-·]\s*", "", s)
        s = re.sub(r"\s+", "", s)
        return s.strip()
    return norm(song.get("title")), norm(song.get("artist"))


def _find_alternative(song):
    """这首歌在其音源播不了时，在别的启用的音源里找同一首歌。找到返回备选歌曲 dict，否则 None。

    顺序：
      1. song.alt_sources —— 搜索合并时记录在同一行上的其他来源（最准，是同一首歌）
      2. 否则按 标题+歌手 在其他启用音源里搜索，要求标题与歌手都归一化相等
         （网易云把翻唱排在前面、B 站搜索会返回跑题结果，所以不能只看第一条）
    只回退一层：备选自身的 alt_sources 不展开。原音源与关闭的音源不参与。
    """
    from sources import get_provider, get_providers
    ref = _song_ref(song)
    if not ref:
        return None
    origin = ref[0]

    # 1) alt_sources
    for alt_id in song.get("alt_sources") or []:
        alt_id = str(alt_id)
        alt_ref = _song_ref({"id": alt_id})
        if not alt_ref:
            continue
        pname, pid, _ = alt_ref
        if pname == origin:
            continue
        p = get_provider(pname)
        if p is None or not p.enabled:
            continue
        try:
            if p.resolve_audio(pid):
                return {"id": "%s_%s" % (pname, pid), "platform": pname, "source_name": pname,
                        "title": song.get("title", ""), "artist": song.get("artist", ""),
                        "album": song.get("album", ""), "duration": song.get("duration", 0),
                        "cover_url": song.get("cover_url", "")}
        except Exception:  # noqa: BLE001
            continue

    # 2) 按标题+歌手搜索
    title, artist = _norm_song_key(song)
    if not title or not artist:
        return None
    query = "%s %s" % (song.get("title", ""), song.get("artist", ""))
    for p in get_providers(enabled_only=True):
        if p.name == origin:
            continue
        try:
            hits = p.search(query, 10) or []
        except Exception:  # noqa: BLE001
            continue
        for hit in hits:
            # 视频平台（如 B 站）的 artist 字段是 UP 主名而非歌手，歌名与歌手名都混在标题里，
            # 所以不能要求相等；判"同一首歌"的标准是：歌名与歌手名都出现在 标题+artist 里。
            # 这样伴奏（只有歌名）、同歌手别的歌（只有歌手）、翻唱（有歌名无原歌手）都会被排除。
            hay_title, hay_artist = _norm_song_key(hit)
            if title not in hay_title:
                continue
            if artist not in hay_artist and artist not in hay_title:
                continue
            pid = p.strip_prefix(hit.get("id", ""))
            try:
                if p.resolve_audio(pid):
                    out = dict(hit)
                    out.pop("alt_sources", None)                   # 不展开第二层
                    out["id"] = "%s_%s" % (p.name, pid)
                    out["platform"] = out["source_name"] = p.name
                    return out
            except Exception:  # noqa: BLE001
                continue
        # 这首歌在该源没有可播的匹配，继续下一个源
    return None


def _is_song_playable(song):
    """检查歌曲是否仍可解析音频；按平台分发给对应 provider。下架/失效/无音频则过滤。

    缓存键：B 站用 bvid（不带前缀，与历史缓存一致）；其他音源用完整 id。
    """
    ref = _song_ref(song)
    if not ref:
        return False
    pname, pid, full_id = ref
    from sources import get_provider
    provider = get_provider(pname)
    if provider is None or not provider.enabled:
        return False
    cache_key = pid if pname == "bilibili" else full_id
    cached = _cache_get_playable(cache_key)
    if cached is not None:
        return cached
    try:
        ok = bool(provider.resolve_audio(pid))
        _cache_set_playable(cache_key, ok, "ok" if ok else "无法解析音频")
        return ok
    except Exception as e:
        log.warning("Playable Filter: %s failed: %s", cache_key, e)
        _cache_set_playable(cache_key, False, str(e))
        return False

def _filter_playable_songs(songs, target_limit=20, max_workers=6):
    """并发过滤不可播放/下架歌曲，保持原顺序。"""
    if not songs:
        return []
    limited = list(songs)[:max(target_limit * 3, target_limit)]
    checked = []
    workers = max(1, min(max_workers, len(limited)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        future_map = {ex.submit(_is_song_playable, song): (idx, song) for idx, song in enumerate(limited)}
        for fut in as_completed(future_map):
            idx, song = future_map[fut]
            ok = False
            try:
                ok = bool(fut.result())
            except Exception:
                ok = False
            if ok:
                checked.append((idx, song))
    playable = []
    for _, song in sorted(checked, key=lambda x: x[0]):
        playable.append(song)
        if len(playable) >= target_limit:
            break
    return playable

def _cache_clone(obj):
    try:
        return copy.deepcopy(obj)
    except Exception:
        return obj


# ===== 图片代理（SSRF防护: 白名单域名） =====
_IMAGE_PROXY_WHITELIST = [
    "bilibili.com", "bilivideo.com", "hdslb.com",
    "music.163.com", "126.net", "127.net",
    "qq.com", "gtimg.com", "qpic.cn",
    "i0.hdslb.com", "i1.hdslb.com", "i2.hdslb.com"
]

def _is_safe_url(url):
    """检查URL是否安全（白名单域名 + 禁止内网IP）"""
    try:
        parsed = urlparse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        hostname = parsed.hostname
        if not hostname:
            return False
        try:
            ip = ipaddress.ip_address(hostname)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast:
                return False
        except ValueError:
            pass
        hostname_lower = hostname.lower()
        for allowed in _IMAGE_PROXY_WHITELIST:
            if hostname_lower == allowed or hostname_lower.endswith("." + allowed):
                return True
        return False
    except Exception:
        return False

# 图片内存缓存（LRU，最多300条，每条最大5MB，总上限1.5GB）
_image_cache = {}  # cache_key -> (content, expire_time)
_IMAGE_CACHE_MAX = 300
_IMAGE_CACHE_TOTAL_LIMIT = 1.5 * 1024 * 1024 * 1024  # 1.5GB
_image_cache_size = 0

def _image_cache_evict():
    """LRU清理：超数量或总容量超限时淘汰最旧的"""
    global _image_cache_size
    if len(_image_cache) <= _IMAGE_CACHE_MAX and _image_cache_size <= _IMAGE_CACHE_TOTAL_LIMIT:
        return
    sorted_keys = sorted(_image_cache.keys(), key=lambda k: _image_cache[k][1])
    for k in sorted_keys:
        content, _ = _image_cache[k]
        _image_cache_size -= len(content)
        del _image_cache[k]
        if len(_image_cache) <= _IMAGE_CACHE_MAX and _image_cache_size <= _IMAGE_CACHE_TOTAL_LIMIT:
            break

def _image_cache_add(key, content, ttl=30):
    """添加缓存项，自动触发LRU淘汰"""
    global _image_cache_size
    _image_cache[key] = (content, time.time() + ttl)
    _image_cache_size += len(content)
    if len(_image_cache) > _IMAGE_CACHE_MAX or _image_cache_size > _IMAGE_CACHE_TOTAL_LIMIT:
        _image_cache_evict()

# Image proxy connection pool
_img_session = None
_IMAGE_PROXY_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
]

_BILI_CDN_HOSTS = ["i0.hdslb.com", "i1.hdslb.com", "i2.hdslb.com", "i3.hdslb.com", "archive.biliimg.com"]

def _get_img_session():
    global _img_session
    import requests as _req
    if _img_session is None:
        import requests.adapters
        _img_session = _req.Session()
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=20, pool_maxsize=50, max_retries=2, pool_block=False
        )
        _img_session.mount("https://", adapter)
        _img_session.mount("http://", adapter)
    return _img_session


# ===== 音频流代理全局Session（连接池复用，加速播放起播） =====
_stream_session = None

def _get_stream_session():
    global _stream_session
    if _stream_session is None:
        import requests.adapters
        _stream_session = requests.Session()
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=10, pool_maxsize=30, max_retries=1,
            pool_block=False
        )
        _stream_session.mount("https://", adapter)
        _stream_session.mount("http://", adapter)
    return _stream_session

# 音频URL短时缓存（60秒，B站DASH URL约3-5分钟有效）
_audio_url_cache = {}  # bvid -> (url, expire_time)
_AUDIO_URL_CACHE_TTL = 60
_AUDIO_URL_CACHE_MAX = 200
