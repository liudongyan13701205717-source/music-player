"""
启动时预填充指纹库 + 每日热歌推荐
"""
import os, sys, time, json, tempfile, subprocess, threading, hashlib
import requests as _req

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BILI_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://www.bilibili.com/",
    "Origin": "https://www.bilibili.com",
}

# 缓存热歌列表
_HOT_SONGS_CACHE = []
_HOT_SONGS_TIME = 0

def _call_bili_api(url, params=None):
    """调用B站API"""
    try:
        resp = _req.get(url, params=params, headers=BILI_HEADERS, timeout=15)
        if resp.status_code == 200:
            return resp.json()
    except:
        pass
    return None

def get_hot_songs(synchronous=True):
    """获取B站热门歌曲（1小时缓存）"""
    global _HOT_SONGS_CACHE, _HOT_SONGS_TIME
    now = time.time()
    
    # 有缓存直接返回
    if _HOT_SONGS_CACHE and now - _HOT_SONGS_TIME < 3600:
        return _HOT_SONGS_CACHE
    
    # 第一次调用：如果同步模式，等待后台加载结果
    if not _HOT_SONGS_CACHE:
        if synchronous:
            _load_hot_songs_bg()
        else:
            threading.Thread(target=_load_hot_songs_bg, daemon=True).start()
        return _HOT_SONGS_CACHE
    
    # 缓存过期但还有旧数据：返回旧数据，后台刷新
    if not synchronous:
        threading.Thread(target=_load_hot_songs_bg, daemon=True).start()
    else:
        _load_hot_songs_bg()
    return _HOT_SONGS_CACHE

def _load_hot_songs_bg():
    """后台加载热歌列表"""
    global _HOT_SONGS_CACHE, _HOT_SONGS_TIME
    songs = []
    
    hot_queries = [
        "2024 热门 歌曲 TOP", "抖音 热歌 2024", "周杰伦 最火",
        "林俊杰 热门", "华语 热歌 榜", "Beyond 经典",
        "邓紫棋 热门", "薛之谦 热门", "毛不易", "周深",
        "陈奕迅 热门", "五月天 热门", "经典 老歌 合集",
    ]
    
    for query in hot_queries:
        try:
            from sources.bilibili import search_bilibili
            results = search_bilibili(query, limit=5)
            if results:
                for s in results:
                    song = {
                        "title": s.get("title", ""),
                        "artist": s.get("artist", ""),
                        "bvid": s.get("_bvid", ""),
                        "aid": s.get("_aid", ""),
                        "cover": s.get("cover_url", ""),
                        "platform": "bilibili"
                    }
                    if song["bvid"] and not any(x.get("bvid") == song["bvid"] for x in songs):
                        songs.append(song)
            time.sleep(0.3)
        except:
            pass
    
    if songs:
        _HOT_SONGS_CACHE = songs
        _HOT_SONGS_TIME = time.time()

def pre_fill_fingerprints(app_ref=None, max_songs=200):
    """
    预填充指纹库：爬取B站热歌→下载音频片段→采指纹→入库
    在后台线程运行，不阻塞启动
    """
    from core.recognition import (
        extract_fingerprint, _store_fingerprint, get_fingerprint_db_size
    )
    
    # 如果库已经有足够数据，跳过
    existing = get_fingerprint_db_size()
    if existing >= 50:
        print(f"[指纹库] 已有 {existing} 首，跳过预填充")
        return existing
    
    print(f"[指纹库] 开始预填充（现有 {existing} 首）...")
    
    songs = get_hot_songs()
    if not songs:
        # 回退：用关键词搜索热门歌曲
        songs = _fallback_search()
    
    count = 0
    for song in songs[:max_songs]:
        if count >= max_songs:
            break
        
        bvid = song.get("bvid", "")
        title = song.get("title", "")
        artist = song.get("artist", "")
        
        if not bvid or not title:
            continue
        
        try:
            # 获取音频URL
            from sources.bilibili import get_bilibili_audio
            audio_url = get_bilibili_audio(bvid)
            if not audio_url:
                continue
            
            # 下载前8秒音频
            headers = dict(BILI_HEADERS)
            headers["Range"] = "bytes=0-524288"  # 512KB ≈ 前10秒
            resp = _req.get(audio_url, headers=headers, timeout=15)
            if resp.status_code not in (200, 206):
                continue
            
            # 保存临时文件
            tmp_fd, tmp_path = tempfile.mkstemp(suffix=".m4a")
            os.close(tmp_fd)
            with open(tmp_path, "wb") as f:
                f.write(resp.content)
            
            # 提取指纹并入库
            try:
                result = extract_fingerprint(tmp_path)
                if result and len(result) >= 5 and result[0] is not None:
                    fp_hash, duration, fingerprint, fp_str, error = result
                    if not error:
                        _store_fingerprint(
                            title, artist, bvid,
                            song.get("aid", ""), "bilibili",
                            fp_hash, duration, fp_str
                        )
                        count += 1
                        if count % 10 == 0:
                            print(f"[指纹库] 预填充进度: {count}/{max_songs}")
            finally:
                try:
                    os.unlink(tmp_path)
                except:
                    pass
            
            time.sleep(0.3)  # 限速
        
        except Exception as e:
            continue
    
    print(f"[指纹库] 预填充完成: {count} 首入库 (总计 {get_fingerprint_db_size()} 首)")
    return count

def _fallback_search():
    """关键词搜索回退（热歌榜不可用时）"""
    from sources.bilibili import search_bilibili
    queries = [
        "2024 热门 音乐", "周杰伦 最火", "抖音 热门 歌曲",
        "林俊杰 经典", "陈奕迅 热门", "华语 热歌",
        "Beyond 经典", "五月天 热门", "邓紫棋",
        "薛之谦 热门", "毛不易", "周深 热门",
        "刘若英 经典", "张学友 经典", "张国荣",
    ]
    songs = []
    for q in queries:
        try:
            results = search_bilibili(q, limit=10)
            if results:
                for s in results:
                    if s.get("_bvid") and s.get("title"):
                        songs.append({
                            "title": s.get("title", ""),
                            "artist": s.get("artist", ""),
                            "bvid": s.get("_bvid", ""),
                            "aid": s.get("_aid", ""),
                            "platform": "bilibili"
                        })
            time.sleep(0.3)
        except:
            pass
    return songs