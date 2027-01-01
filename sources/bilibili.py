"""
哔哩哔哩音乐源（B站视频音乐提取）
使用 B站官方 DASH API 获取音频流。
2026-05-11 更新：添加音乐分区过滤 + Cookie登录支持。
"""
import requests
import os
import subprocess
import json
import re
import time as _time

# pythonw 下启动 curl 不弹黑框（CREATE_NO_WINDOW 仅 Windows）
_SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
import random as _random
from sources.base import SourceProvider

# ── 反检测：User-Agent 轮换池（Chrome 120-130, Windows/Mac） ──
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
]

def _random_ua():
    return _random.choice(_USER_AGENTS)

def _random_delay(min_s=0.3, max_s=1.5):
    """随机延迟，避免请求频率指纹"""
    _time.sleep(_random.uniform(min_s, max_s))

def _base_headers():
    """每次生成新 headers（含随机 UA）"""
    return {
        "User-Agent": _random_ua(),
        "Referer": "https://www.bilibili.com/",
        "Origin": "https://www.bilibili.com",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-site",
        "Sec-Ch-Ua": '"Chromium";v="131", "Not_A Brand";v="24"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"Windows"',
    }

# 保留旧常量供外部引用
HEADERS = _base_headers()


# B站音乐相关分区名称（typename白名单）
MUSIC_TYPENAMES = {
    '音乐综合', '原创音乐', '翻唱', 'VOCALOID·UTAU', '电音',
    '演奏', 'MV', '音乐现场', '音乐教学',
    '说唱', '嘻哈', '流行', '摇滚', '民谣',
    'ACG音乐', '华语MV', 'OP/ED/OST', 'Remix',
    '音乐选集', '电台', 'KTV', '乐评盘点',
    '音频', '歌单', '试听',
}

# 标题黑名单关键词（非音乐内容过滤）
NON_MUSIC_TITLE_KEYWORDS = [
    '游戏', '解说', '搞笑', '电影', '电视剧', '综艺', '直播',
    '教程', '攻略', '实况', '开箱', '测评', '广告', '带货',
    'vlog', '吃播', '美食', '旅行', '教程', '教学片',
    '纪录片', '动画', '漫画', '小说', '广播剧',
]

# 音乐时长范围（秒）
MUSIC_DURATION_MIN = 45
MUSIC_DURATION_MAX = 900  # 15分钟

# Cookie持久化路径
COOKIE_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "bilibili_session.json")

# curl 路径（自动查找）
_CURL_PATH = None
def _get_curl():
    global _CURL_PATH
    if _CURL_PATH is None:
        import shutil
        _CURL_PATH = shutil.which('curl') or 'curl'
    return _CURL_PATH

# 模块级Cookie存储
_bili_cookies = {}

def _load_cookies():
    """从文件加载B站登录Cookie"""
    global _bili_cookies
    try:
        if os.path.exists(COOKIE_PATH):
            with open(COOKIE_PATH, 'r') as f:
                _bili_cookies = json.load(f)
            return bool(_bili_cookies)
    except Exception:
        pass
    return False


def save_cookies(cookie_str: str) -> bool:
    """保存B站Cookie字符串到文件（供登录接口调用）"""
    global _bili_cookies
    cookies = {}
    try:
        from http.cookies import SimpleCookie
        sc = SimpleCookie()
        sc.load(cookie_str)
        for k, morsel in sc.items():
            cookies[k] = morsel.value
    except Exception:
        for item in cookie_str.split(';'):
            item = item.strip()
            if '=' in item:
                k, v = item.split('=', 1)
                cookies[k.strip()] = v.strip()
    if cookies:
        _bili_cookies = cookies
        try:
            os.makedirs(os.path.dirname(COOKIE_PATH), exist_ok=True)
            with open(COOKIE_PATH, 'w') as f:
                json.dump(cookies, f)
            return True
        except Exception:
            pass
    return False


def get_cookie_string() -> str:
    """获取Cookie字符串（用于注入请求头）"""
    if not _bili_cookies:
        _load_cookies()
    if _bili_cookies:
        return '; '.join([f"{k}={v}" for k, v in _bili_cookies.items()])
    return ""


def _make_session():
    """创建带Cookie的Session（避免B站-412风控）"""
    session = requests.Session()
    session.headers.update(_base_headers())

    # 1) 注入用户登录Cookie（可选）
    cookie_str = get_cookie_string()
    if cookie_str:
        # 放进 headers，requests 会带上
        session.headers['Cookie'] = cookie_str

    # 2) 访问一次首页，拿基础cookie（buvid3/b_nut等），可显著降低-412
    try:
        session.get('https://www.bilibili.com/', timeout=8)
    except Exception:
        pass

    return session


def search_bilibili(query: str, limit: int = 10, page: int = 1) -> list:
    """搜索B站视频中的音乐（B站搜索 + 过滤 + 自动降级兜底）

    说明：部分中文关键词（例如“晴天”）在严格模式（tids=3 + typename白名单）下可能被全部过滤成0。
    策略：
    1) 先严格模式：tids=3 + typename 白名单
    2) 如果不足 limit，则自动降级：取消 tids 限制，并放宽 typename 条件（允许包含“音乐/MV/音频”）
    """
    results = []

    def _clean_title(raw_title: str) -> str:
        t = re.sub(r'<[^>]+>', '', raw_title or '').strip()
        t = re.sub(r'【[^】]*】', '', t)
        t = re.sub(r'\([^)]*\)', '', t)
        t = re.sub(r'\[[^\]]*\]', '', t)
        t = re.sub(r'\s+', ' ', t).strip()
        return t

    def _typename_level(typename: str, level: int) -> bool:
        """4层降级过滤：
        level 0: 严格——必须在 MUSIC_TYPENAMES 白名单
        level 1: 白名单（同0，但API侧去掉了tids限制）
        level 2: 宽松——白名单 或 含"音乐/MV/音频"
        level 3: 全放——只保留标题黑名单+时长过滤
        """
        typename = (typename or '').strip()
        if level <= 1:
            return typename in MUSIC_TYPENAMES
        if level == 2:
            if typename in MUSIC_TYPENAMES:
                return True
            return any(kw in typename for kw in ('音乐', 'MV', '音频'))
        return True  # level 3: 全放

    def _filter_and_build(video: dict, level: int):
        typename = video.get('typename', '') or ''
        if not _typename_level(typename, level):
            return None

        clean_title = _clean_title(video.get('title', ''))
        if not clean_title:
            return None

        title_lower = clean_title.lower()
        if any(kw in title_lower for kw in NON_MUSIC_TITLE_KEYWORDS):
            # 精确歌名场景：B站标题里可能出现“MV/试听/录音棚”等黑名单字样，但仍然是音乐。
            # 当查询词本身出现在标题里时，不因这些词直接过滤。
            q_lower = (query or '').strip().lower()
            if not q_lower or q_lower not in title_lower:
                return None

        duration_sec = parse_duration(video.get('duration', '0:00'))
        if duration_sec < MUSIC_DURATION_MIN or duration_sec > MUSIC_DURATION_MAX:
            return None

        bvid = video.get('bvid', '')
        aid = video.get('aid', '')
        if not bvid:
            return None

        return {
            'id': f"bilibili_{bvid}",
            'title': clean_title,
            'artist': video.get('author', ''),
            'album': f"B站 - {typename}",
            'duration': duration_sec,
            'cover_url': video.get('pic', ''),
            'play_url': None,
            'platform': 'bilibili',
            'platform_name': '哔哩哔哩',
            '_bvid': bvid,
            '_aid': aid,
        }

    try:
        # 生成基础 cookie（降低风控）
        import time as _t, random as _r
        ts = str(int(_t.time() * 1000))
        rand_hex = ''.join([str(_r.randint(0, 9)) for _ in range(8)])
        fake_buvid3 = f"{rand_hex}{ts}infoc"
        cookie_str = get_cookie_string()
        cookie_header = cookie_str if cookie_str else f"buvid3={fake_buvid3}; in_alone=1"

        import subprocess
        import urllib.parse
        encoded_query = urllib.parse.quote((query or '').strip())
        if not encoded_query:
            return []

        def _call_search(level: int, page: int = 1) -> list:
            """level 0: tids=3, levels 1-3: 无 tids"""
            ps = min(limit * 3, 50)
            if level == 0:
                url = (
                    f"https://api.bilibili.com/x/web-interface/search/type?keyword={encoded_query}"
                    f"&search_type=video&order=totalrank&tids=3&duration=0&page={page}&page_size={ps}"
                )
            else:
                url = (
                    f"https://api.bilibili.com/x/web-interface/search/type?keyword={encoded_query}"
                    f"&search_type=video&order=totalrank&duration=0&page={page}&page_size={ps}"
                )

            headers = {
                'User-Agent': _random_ua(),
                'Referer': 'https://www.bilibili.com/',
                'Origin': 'https://www.bilibili.com',
                'Accept': 'application/json, text/plain, */*',
                'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
                'Cookie': cookie_header,
            }
            body = None
            # requests 为主：Android(APK 内置 Python) 没有 curl 子进程可调，
            # 之前在这类环境 B 站搜索直接失败（"手机版无法加载B站音乐"）。
            try:
                import requests as _rq
                resp = _rq.get(url, headers=headers, timeout=8)
                body = resp.text
            except Exception:
                body = None
            # curl 回退（requests 异常时）
            if not (body or '').strip():
                try:
                    import subprocess as _sp
                    cmd = [_get_curl(), '-sL', '--max-time', '8', '--compressed']
                    for k, v in headers.items():
                        cmd += ['-H', f'{k}: {v}']
                    cmd.append(url)
                    r = _sp.run(cmd, capture_output=True, text=True, timeout=20,
                                creationflags=_SUBPROCESS_FLAGS)
                    body = r.stdout or ''
                except Exception:
                    return []

            if not (body or '').strip():
                return []

            data = json.loads(body)
            if data.get('code') != 0:
                return []
            return (data.get('data') or {}).get('result') or []

        page = max(1, int(page or 1))
        if page > 1:
            # 翻页（无限滚动第 2 页起）：不做 4 层降级，直接取该页的无限制结果
            # （第 1 页已用最宽的 level 跑过；降级只会把同页重复拿一遍）
            for v in _call_search(1, page=page):
                item = _filter_and_build(v, 3)
                if item:
                    results.append(item)
                    if len(results) >= limit:
                        break
            return results
        # 第 1 页：4层降级 0→1→2→3，每层翻2页
        for level in range(4):
            if level > 0:
                _random_delay(0.05, 0.15)  # 降级时加短延迟
            for pg in range(1, 3):
                _random_delay(0.02, 0.08)  # 翻页间隔缩短
                for v in _call_search(level, page=pg):
                    item = _filter_and_build(v, level)
                    if item:
                        results.append(item)
                        if len(results) >= limit:
                            return results
                if len(results) >= limit:
                    break
            if len(results) >= limit:
                break

    except Exception as e:
        print(f"[Bilibili] Search error: {e}")

    return results


def parse_duration(duration_str: str) -> int:
    """解析 'MM:SS' 或 'HH:MM:SS' 格式为秒"""
    if not duration_str:
        return 0
    parts = duration_str.split(":")
    if len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    elif len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    return 0


def get_bilibili_audio(bvid: str) -> str:
    """使用 B站官方 player API 获取 DASH 音频流直链（支持登录Cookie获取更高质量）"""
    import requests as _req

    try:
        s = _make_session()
        s.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://www.bilibili.com/',
            'Origin': 'https://www.bilibili.com'
        })

        # 1. 获取视频 cid
        resp = s.get(
            f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
            timeout=10
        )
        
        # 检查API响应状态
        if resp.status_code != 200:
            print(f"[Bilibili] View API status {resp.status_code} for {bvid}")
            return ""
            
        # 检查响应内容类型
        if 'application/json' not in resp.headers.get('Content-Type', ''):
            print(f"[Bilibili] View API returned non-JSON for {bvid}")
            return ""
            
        data = resp.json()
        if data.get('code') != 0:
            print(f"[Bilibili] View API error code {data.get('code')}: {data.get('message', '')} for {bvid}")
            return ""
            
        cid = data.get("data", {}).get("cid", 0)
        if not cid:
            print(f"[Bilibili] Cannot get cid for {bvid}")
            return ""

        # 2. 获取 DASH 流直链
        resp2 = s.get(
            "https://api.bilibili.com/x/player/playurl",
            params={
                "bvid": bvid, "cid": cid,
                "fnval": 4048, "fnver": 0, "fourk": 1,
                "qn": 112,
            },
            timeout=10
        )
        
        # 检查API响应状态
        if resp2.status_code != 200:
            print(f"[Bilibili] Playurl API status {resp2.status_code} for {bvid}")
            return ""
            
        if 'application/json' not in resp2.headers.get('Content-Type', ''):
            print(f"[Bilibili] Playurl API returned non-JSON for {bvid}")
            return ""
            
        pdata = resp2.json()
        if pdata.get('code') != 0:
            print(f"[Bilibili] Playurl API error code {pdata.get('code')}: {pdata.get('message', '')} for {bvid}")
            return ""

        dash = pdata.get("data", {}).get("dash", {})
        audio_list = dash.get("audio", [])
        if audio_list:
            best = max(audio_list, key=lambda a: a.get("bandwidth", 0))
            url = best.get("baseUrl") or best.get("base_url", "")
            if url:
                return url

        durl = pdata.get("data", {}).get("durl", [])
        if durl:
            return durl[0].get("url", "")

        print(f"[Bilibili] No audio URL: code={pdata.get('code')}, msg={pdata.get('message','')}")
        return ""
    except Exception as e:
        print(f"[Bilibili] Get audio URL error: {e}")
        return ""


def get_bilibili_cover(bvid: str) -> str:
    """获取B站视频封面（带缓存）"""
    try:
        import requests as _req
        s = _req.Session()
        s.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://www.bilibili.com/'
        })
        resp = s.get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", timeout=8)
        data = resp.json()
        return data.get("data", {}).get("pic", "")
    except Exception:
        return ""


def get_bilibili_video(bvid: str, want_both: bool = False):
    """获取B站视频流直链（用于MP4下载）。

    want_both=False（默认/兼容）：优先 durl（720p完整mp4），其次 DASH（MERGED|格式）
    want_both=True：返回 dict {'durl_video': str, 'dash_audio': str}
    
    durl_video 是 B站 自合成的完整mp4，音画已校准，作为视频轨基准；
    dash_audio 是最高质量纯音频流，叠加到 durl 视频轨上可避免 DASH-only 合并的同步偏移。
    """
    import requests as _req

    try:
        s = _make_session()

        resp = s.get(
            f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
            timeout=10
        )
        data = resp.json()
        cid = data.get("data", {}).get("cid", 0)
        if not cid:
            return {} if want_both else ""

# fnval=2: 返回 mp4 (durl)，B站自合成，音画同步
        resp2 = s.get(
            "https://api.bilibili.com/x/player/playurl",
            params={
                "bvid": bvid, "cid": cid,
                "fnval": 2, "fnver": 0,
                "qn": 80,
            },
            timeout=10
        )
        pdata = resp2.json()

        durl = pdata.get("data", {}).get("durl", [])
        durl_video = durl[0].get("url", "") if durl else ""

        # 额外请求 DASH（fnval=4048），获取最高质量纯音频流
        dash_audio_url = ""
        try:
            resp3 = s.get(
                "https://api.bilibili.com/x/player/playurl",
                params={
                    "bvid": bvid, "cid": cid,
                    "fnval": 4048, "fnver": 0, "fourk": 1,
                    "qn": 112,
                },
                timeout=10
            )
            pdata3 = resp3.json()
            dash = pdata3.get("data", {}).get("dash", {})
            audio_list = dash.get("audio", [])
            if audio_list:
                best = max(audio_list, key=lambda a: a.get("bandwidth", 0))
                dash_audio_url = best.get("baseUrl") or best.get("base_url", "")
        except Exception:
            pass

        if want_both:
            result = {}
            if durl_video:
                result["durl_video"] = durl_video
            if dash_audio_url:
                result["dash_audio"] = dash_audio_url
            return result

        # 兼容旧行为：优先 durl，降级 DASH
        if durl_video:
            return durl_video

        if dash:
            video_list = dash.get("video", [])
            if video_list and dash_audio_url:
                video_url = max(video_list, key=lambda v: v.get("bandwidth", 0)).get("baseUrl", "")
                if video_url and dash_audio_url:
                    return f"MERGED|{video_url}|{dash_audio_url}"

        return ""
    except Exception as e:
        print(f"[Bilibili] Get video URL error: {e}")
        return {} if want_both else ""


def get_bilibili_lyrics(bvid: str, aid: str = "") -> list:
    """获取B站视频字幕（CC字幕）"""
    import requests as _req
    try:
        # 1. 获取cid
        s = _make_session()
        if bvid:
            resp = s.get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", timeout=10)
        else:
            resp = s.get(f"https://api.bilibili.com/x/web-interface/view?aid={aid}", timeout=10)
        data = resp.json()
        if data.get("code") != 0:
            return []
        cid = data.get("data", {}).get("cid", 0)
        if not cid:
            return []

        # 2. 获取字幕列表
        resp2 = s.get(
            "https://api.bilibili.com/x/player/v2",
            params={"bvid": bvid, "aid": aid, "cid": cid},
            timeout=10
        )
        pdata = resp2.json()
        if pdata.get("code") != 0:
            return []

        subtitle = pdata.get("data", {}).get("subtitle", {})
        subtitles = subtitle.get("list", [])
        if not subtitles:
            return []

        # 3. 取第一条字幕的json_url并解析
        sub_url = subtitles[0].get("subtitle_url", "")
        if not sub_url:
            return []

        resp3 = s.get(sub_url, timeout=10)
        sub_data = resp3.json()
        subs = sub_data.get("body", [])
        if not subs:
            return []

        # 4. 转换为 {time, text} 格式
        lyrics = []
        for item in subs:
            lyrics.append({
                "time": item.get("from", 0),
                "text": item.get("content", "")
            })
        return lyrics
    except Exception as e:
        print(f"[Bilibili] Get lyrics error: {e}")
        return []


def get_lyrics_from_netease(artist: str, title: str, duration=None) -> list:
    """从网易云获取歌词（免费，无需登录）。
    修复：搜索候选须经 core.lyricmatch.pick_best_match 验证，绝不取第一首凑数。"""
    import requests as _req
    from core.lyricmatch import clean_artist, is_non_original, parse_video_title, pick_best_match
    try:
        # 翻唱/Live/片段/教学/remix 等：不是原曲 → 不配词（宁可无词，不给错词）
        if is_non_original(title):
            return []
        # B 站搜索结果的 artist 是 UP 主名，真歌手藏在标题里 → 用 parse_video_title
        want_title, want_artist = parse_video_title(title, artist)
        if not want_artist:
            want_artist = clean_artist(artist)
        if not want_title:
            return []

        query = want_title
        if want_artist:
            query = want_artist + ' ' + want_title
        resp = _req.get(
            "https://music.163.com/api/search/get",
            params={"type": "1", "limit": "5", "s": query},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://music.163.com/"},
            timeout=10
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        if data.get("code") != 200:
            return []
        songs = data.get("result", {}).get("songs", [])
        if not songs:
            return []

        # 候选验证：清洗后的歌名/歌手与搜索结果比对，不匹配则宁可无词也不错词
        # netease 现行字段是 artists，旧版/部分镜像用 ar；qq 用 singer
        candidates = []
        for s in songs[:5]:
            cand_artist = "/".join(a.get("name", "") for a in (s.get("artists") or s.get("ar") or []) if a.get("name")) or (s.get("artist") or "")
            dur_ms = s.get("duration") or s.get("dt") or 0
            candidates.append({"title": s.get("name", ""), "artist": cand_artist,
                               "duration": (dur_ms / 1000.0) if dur_ms else None, "_song": s})
        best = pick_best_match(candidates, want_title, want_artist, want_duration=duration)
        if not best:
            return []
        song_id = best["_song"].get("id")
        if not song_id:
            return []
        get_lyrics_from_netease.last_matched = {"title": best["title"], "artist": best["artist"]}

        resp2 = _req.get(
            f"https://music.163.com/api/song/lyric?id={song_id}&lv=-1&tv=-1",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://music.163.com/"},
            timeout=10
        )
        lrc_data = resp2.json()
        lrc_text = (lrc_data.get("lrc") or {}).get("lyric", "")
        return _parse_lrc(lrc_text)
    except Exception as e:
        print(f"[Netease] lyrics error: {e}")
        return []


def _clean_artist_title(artist: str, title: str):
    """清理歌手名/歌名"""
    clean_title = re.sub(r'\s*[\(\[].*?[\)\]]\s*', '', title or '').strip()
    clean_artist = re.sub(r'\s*[\(\[].*?[\)\]]\s*', '', artist or '').strip()
    # 去除B站标题中的多余描述
    clean_title = re.sub(r'[-—].*$', '', clean_title).strip()
    return clean_title, clean_artist


def _parse_lrc(lrc_text: str) -> list:
    """解析LRC歌词文本，支持有时间戳和无时间戳两种"""
    if not lrc_text:
        return []
    lyrics = []
    meta_prefixes = ('作词', '作曲', '编曲', '制作人', '和声', '吉他', '贝斯', '鼓', '录音', '混音', '母带', '监制', '配唱', '词：', '曲：', '演唱：', '原唱：')
    has_timestamps = False
    plain_lines = []
    
    for line in lrc_text.split('\n'):
        line = line.strip()
        if not line:
            continue
        m = re.match(r'\[(\d{1,2}):(\d{2})(?:\.(\d{2,3}))?\](.*)', line)
        if m:
            has_timestamps = True
            text = m.group(4).strip()
            if text and not any(text.startswith(p) for p in meta_prefixes):
                minutes = int(m.group(1))
                seconds = int(m.group(2))
                ms = int(m.group(3).ljust(3, '0')[:3]) if m.group(3) else 0
                lyrics.append({"time": minutes * 60 + seconds + ms / 1000.0, "text": text})
        else:
            if not any(line.startswith(p) for p in meta_prefixes):
                if has_timestamps:
                    continue
                plain_lines.append(line)
    
    if not has_timestamps and plain_lines:
        for i, text in enumerate(plain_lines):
            lyrics.append({"time": i * 5.0, "text": text})
    return lyrics


def get_lyrics_from_qq(artist: str, title: str, duration=None) -> list:
    """从QQ音乐获取歌词。
    修复：搜索候选须经 core.lyricmatch.pick_best_match 验证，绝不取第一首凑数。"""
    import requests as _req
    from core.lyricmatch import clean_artist, is_non_original, parse_video_title, pick_best_match
    try:
        # 翻唱/Live/片段/教学/remix 等：不是原曲 → 不配词（宁可无词，不给错词）
        if is_non_original(title):
            return []
        # B 站搜索结果的 artist 是 UP 主名，真歌手藏在标题里 → 用 parse_video_title
        want_title, want_artist = parse_video_title(title, artist)
        if not want_artist:
            want_artist = clean_artist(artist)
        if not want_title:
            return []

        query = want_title
        if want_artist:
            query = want_artist + ' ' + want_title

        resp = _req.get(
            # 2026-12-26：旧接口 soso/fcgi-bin/client_search_cp 已下线（HTTP 500），改用当前 web 端的搜索接口
            "https://u.y.qq.com/cgi-bin/musicu.fcg",
            params={"data": json.dumps({
                "req": {"module": "music.search.SearchCgiService", "method": "DoSearchForQQMusicMobile",
                        "param": {"query": query, "num_per_page": 5, "page_num": 1, "search_type": 0}}
            }, ensure_ascii=False)},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://y.qq.com/"},
            timeout=10
        )
        data = resp.json()
        # item_song 本身是歌曲列表（不是 {"list": [...]}）
        songs = (((data.get("req") or {}).get("data") or {}).get("body") or {}).get("item_song") or []
        if not songs:
            return []

        # 候选验证：清洗后的歌名/歌手与搜索结果比对，不匹配则宁可无词也不错词
        candidates = []
        for s in songs[:5]:
            singers = s.get("singer") or []
            cand_artist = "/".join(x.get("name", "") for x in singers if x.get("name"))
            dur_s = s.get("interval") or 0
            candidates.append({"title": s.get("name", ""), "artist": cand_artist,
                               "duration": float(dur_s) if dur_s else None, "_song": s})
        best = pick_best_match(candidates, want_title, want_artist, want_duration=duration)
        if not best:
            return []
        songmid = best["_song"].get("mid")
        if not songmid:
            return []
        get_lyrics_from_qq.last_matched = {"title": best["title"], "artist": best["artist"]}

        resp2 = _req.get(
            "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg",
            params={"songmid": songmid, "format": "json", "nobase64": 1, "g_tk": "5381"},
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://y.qq.com/portal/player.html", "Origin": "https://y.qq.com"},
            timeout=10
        )
        text2 = resp2.text
        # Remove JSONP wrapper
        if text2.startswith('{'):
            data2 = json.loads(text2)
        else:
            data2 = json.loads(text2[text2.find('(')+1:text2.rfind(')')])
        
        if data2.get("retcode") != 0 or data2.get("code") != 0:
            return []
        return _parse_lrc(data2.get("lyric", ""))
    except Exception as e:
        print(f"[QQ] lyrics error: {e}")
        return []


def get_bilibili_subtitle(bvid: str) -> list:
    """获取B站视频字幕/歌词（AI字幕 + CC字幕）"""
    import requests as _req
    try:
        # 1. 获取视频cid
        headers = _base_headers()
        resp = _req.get(
            f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
            headers=headers, timeout=10
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        if data.get("code") != 0:
            return []
        pages = data.get("data", {}).get("pages", [])
        if not pages:
            return []
        cid = pages[0].get("cid")
        aid = data.get("data", {}).get("aid", "")
        if not cid:
            return []
        
        # 2. 获取字幕列表
        resp2 = _req.get(
            f"https://api.bilibili.com/x/player/v2?bvid={bvid}&cid={cid}",
            headers=headers, timeout=10
        )
        if resp2.status_code != 200:
            return []
        data2 = resp2.json()
        subtitles = (data2.get("data", {}).get("subtitle", {}) or {}).get("subtitles", [])
        
        if not subtitles:
            # 没有字幕，尝试用歌名从网易云/QQ音乐获取
            title = data.get("data", {}).get("title", "")
            artist = ""
            # 从标题提取歌手
            m = re.match(r'(.+?)[\-—–].+', title)
            if m:
                artist = m.group(1).strip()
            return get_lyrics_multi(artist, title)
        
        # 3. 下载第一个中文字幕
        sub_url = subtitles[0].get("subtitle_url", "")
        if not sub_url:
            return []
        if sub_url.startswith("//"):
            sub_url = "https:" + sub_url
        
        resp3 = _req.get(sub_url, headers=headers, timeout=10)
        if resp3.status_code != 200:
            return []
        sub_data = resp3.json()
        
        # 4. 转换为LRC格式
        lyrics = []
        for item in sub_data.get("body", []):
            start = item.get("from", 0)
            text = item.get("content", "").strip()
            if text:
                lyrics.append({"time": start, "text": text})
        return lyrics
    except Exception as e:
        print(f"[B站字幕] 获取失败: {e}")
        return []


def get_lyrics_multi(artist: str, title: str, duration=None) -> list:
    """多源歌词：依次尝试 QQ音乐 → 网易云 → LRCLIB → 酷狗（全部服务端调用）。
    命中时把所选候选记到 last_matched（title/artist），供路由层透出给 UI。
    每个源都先过 parse_video_title + pick_best_match 严格校验（宁缺勿错）。"""
    from sources.lyrics_extra import get_lyrics_from_lrclib, get_lyrics_from_kugou
    sources = [get_lyrics_from_qq, get_lyrics_from_netease, get_lyrics_from_lrclib, get_lyrics_from_kugou]
    for func in sources:
        try:
            func.last_matched = None
        except AttributeError:
            pass
        try:
            lyrics = func(artist, title, duration)
        except Exception:  # noqa: BLE001 — 单源异常不拖垮其它源
            lyrics = []
        if lyrics:
            get_lyrics_multi.last_matched = getattr(func, "last_matched", None) or {"title": "", "artist": ""}
            return lyrics
    get_lyrics_multi.last_matched = None
    return []


# 启动时加载Cookie
_load_cookies()


# ===== 音源 provider（由 sources/__init__.py 自动发现） =====
class BilibiliProvider(SourceProvider):
    """哔哩哔哩音源。方法体都从本模块取函数（而不是绑定固定对象），
    以便调用方 monkeypatch 模块级函数时仍然生效。"""

    name = "bilibili"
    display_name = "哔哩哔哩"

    def search(self, query, limit=10, page=1):
        try:
            return search_bilibili(query, limit, page) or []
        except Exception as e:  # noqa: BLE001
            print(f"[Source:bilibili] Error: {e}")
            return []

    def resolve_audio(self, song_id):
        bvid = self.strip_prefix(song_id)
        if not bvid:
            return None
        try:
            return get_bilibili_audio(bvid) or None
        except Exception:  # noqa: BLE001
            return None

    def get_stream_url(self, song_id):
        bvid = self.strip_prefix(song_id)
        if not bvid:
            return None
        return f"/api/stream/bilibili?bvid={bvid}"

    def proxy_headers(self):
        return _base_headers()


PROVIDER = BilibiliProvider()
