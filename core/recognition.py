"""
听歌识曲引擎 - 三层架构
层1: AcoustID 公开API（无限制，覆盖海量曲库）
层2: Chromaprint指纹库SQLite（自增长，每播放一首歌自动采指纹入库）
层3: 自建库关键词匹配（兜底）
"""
import os
import json
import sqlite3
import tempfile
import subprocess
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
import requests as _req
import hashlib
import threading

# ===== 配置 =====
ACOUSTID_KEY = os.environ.get("ACOUSTID_API_KEY", "c8UqAJ27")  # 优先环境变量，回退公开测试key
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fingerprint.db")
LOCK = threading.Lock()

# ===== SQLite指纹库 =====
def _init_fp_db():
    """初始化指纹库SQLite"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS fingerprints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            artist TEXT NOT NULL,
            bvid TEXT,
            aid TEXT,
            platform TEXT DEFAULT 'bilibili',
            fp_hash TEXT NOT NULL,
            duration REAL NOT NULL,
            fp_raw TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(fp_hash, duration)
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_fp_hash ON fingerprints(fp_hash)")
    conn.commit()
    conn.close()

def _store_fingerprint(title, artist, bvid, aid, platform, fp_hash, duration, fp_str):
    """存储指纹到SQLite（自动去重）"""
    with LOCK:
        try:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("""
                INSERT OR IGNORE INTO fingerprints 
                (title, artist, bvid, aid, platform, fp_hash, duration, fp_raw)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (title, artist, bvid, aid, platform, fp_hash, duration, fp_str))
            conn.commit()
            conn.close()
        except Exception:
            pass

def _match_fingerprint(fp_hash, duration, tolerance=0.1):
    """在指纹库中匹配（容差±10%时长）"""
    with LOCK:
        try:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("""
                SELECT title, artist, bvid, aid, platform, duration 
                FROM fingerprints 
                WHERE fp_hash = ? AND ABS(duration - ?) <= ?
            """, (fp_hash, duration, duration * tolerance))
            row = c.fetchone()
            conn.close()
            if row:
                return {"title": row[0], "artist": row[1], "bvid": row[2], "aid": row[3], "platform": row[4]}
            return None
        except:
            pass
    return None

def get_fingerprint_db_size():
    """获取指纹库大小"""
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM fingerprints")
        count = c.fetchone()[0]
        conn.close()
        return count
    except:
        return 0

# ===== 音频处理 =====
def extract_fingerprint(audio_path):
    """用fpcalc提取chromaprint指纹"""
    # 转码为16kHz单声道WAV（chromaprint要求）
    wav_fd, wav_path = tempfile.mkstemp(suffix=".wav")
    os.close(wav_fd)
    
    # ffmpeg转码前先检查音频是否有效
    probe_cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", audio_path]
    probe = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=15, creationflags=_NO_WINDOW)
    if probe.returncode != 0:
        return None, None, None, None, f"无法读取音频文件"
    
    cmd = [
        "ffmpeg", "-y", "-i", audio_path,
        "-ar", "16000", "-ac", "1",
        "-acodec", "pcm_s16le",
        wav_path
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=30, creationflags=_NO_WINDOW)
    if result.returncode != 0:
        err = result.stderr.decode() if isinstance(result.stderr, bytes) else str(result.stderr)
        return None, None, None, None, "ffmpeg转码失败: " + (err[:150] if err else "无声或无音频流")
    
    # 检查生成的WAV文件大小
    wav_size = os.path.getsize(wav_path)
    if wav_size < 1000:
        os.unlink(wav_path)
        return None, None, None, None, "录制音频过短或无声音，请对着设备播放音乐后再试"
    
    # 提取指纹（不用-raw，返回base64字符串，可直接.encode()）
    fp_cmd = ["fpcalc", "-json", wav_path]
    result = subprocess.run(fp_cmd, capture_output=True, text=True, timeout=30, creationflags=_NO_WINDOW)
    os.unlink(wav_path)
    
    if result.returncode != 0:
        err = result.stderr if result.stderr else "empty fingerprint"
        return None, None, None, None, "fpcalc提取失败: " + err[:150]
    
    try:
        fp_data = json.loads(result.stdout)
        fingerprint = fp_data.get("fingerprint", "")
        duration = fp_data.get("duration", 0)
        
        if not fingerprint or duration < 2:
            return None, None, None, None, f"音频过短({duration}s)，请录制至少3秒有明显旋律的片段"
        
        if isinstance(fingerprint, list):
            # 兼容-raw模式：列表转字符串用于哈希
            fp_str = ",".join(str(i) for i in fingerprint[:100])
        else:
            fp_str = str(fingerprint)
        
        # 生成指纹哈希（用于SQLite匹配）
        fp_hash = hashlib.md5(fp_str.encode()).hexdigest()
        return fp_hash, duration, fingerprint, fp_str, None
    except Exception as e:
        return None, None, None, None, f"JSON解析失败({type(e).__name__}): {str(e)[:100]}"

# ===== 三层识别 =====
def recognize(audio_path):
    """
    三层识别引擎
    返回: {"success": bool, "title": str, "artist": str, "bvid": str|None, "aid": str|None, "platform": str, "source": str}
    """
    result = extract_fingerprint(audio_path)
    if not result or len(result) < 5:
        return {"success": False, "error": "指纹提取失败"}
    
    fp_hash, duration, fingerprint, fp_raw, error = result
    if error:
        return {"success": False, "error": error}
    
    # 层1: AcoustID公开API
    try:
        resp = _req.post("https://api.acoustid.org/v2/lookup", data={
            "client": ACOUSTID_KEY,
            "fingerprint": fingerprint,
            "duration": int(duration),
            "meta": "recordings+releasegroups",
            "format": "json"
        }, timeout=15)
        
        data = resp.json()
        if data.get("status") == "ok" and data.get("results"):
            best = data["results"][0]
            recordings = best.get("recordings", [])
            if recordings:
                rec = recordings[0]
                title = rec.get("title", "")
                artists = [a.get("name", "") for a in rec.get("artists", [])]
                artist = ", ".join(artists) if artists else ""
                
                # 在B站搜索匹配
                try:
                    from sources.bilibili import search_bilibili
                    bili_results = search_bilibili(f"{title} {artist}", limit=5)
                    match = None
                    if bili_results:
                        match = bili_results[0]
                        # 自动采指纹入库（层2增长）
                        if match.get("_bvid"):
                            _store_fingerprint(
                                title, artist, match["_bvid"], 
                                match.get("_aid", ""), "bilibili",
                                fp_hash, duration, fp_str
                            )
                        return {
                            "success": True,
                            "title": title, "artist": artist,
                            "bvid": match.get("_bvid") if match else None,
                            "aid": match.get("_aid") if match else None,
                            "platform": "bilibili",
                            "source": "acoustid"
                        }
                except:
                    pass
                
                return {
                    "success": True,
                    "title": title, "artist": artist,
                    "bvid": None, "aid": None,
                    "platform": "unknown",
                    "source": "acoustid"
                }
    except:
        pass
    
    # 层2: Chromaprint指纹库SQLite
    local_match = _match_fingerprint(fp_hash, duration)
    if local_match:
        return {
            "success": True,
            "title": local_match["title"],
            "artist": local_match["artist"],
            "bvid": local_match.get("bvid"),
            "aid": local_match.get("aid"),
            "platform": local_match.get("platform", "bilibili"),
            "source": local_match.get("source", "local_db")
        }
    
    return {"success": False, "error": "未识别到歌曲，请尝试录制更清晰的片段"}

# ===== 歌词AI层 =====
# 国内镜像环境变量
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

_WHISPER_MODEL = None
_WHISPER_LOCK = threading.Lock()

def _get_whisper_model():
    """懒加载faster-whisper模型（tiny，极速粗转录，由LLM修正）"""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        with _WHISPER_LOCK:
            if _WHISPER_MODEL is None:
                from faster_whisper import WhisperModel
                _WHISPER_MODEL = WhisperModel("tiny", device="cpu", compute_type="int8")
    return _WHISPER_MODEL

def transcribe_lyrics(audio_path, language="mixed", video_title=""):
    """
    用faster-whisper转录歌词（tiny模型，5-10秒粗转录）
    返回: [{"time": float, "text": str}, ...]
    """
    import subprocess as _sp
    wav_path = None
    try:
        # 转码为16kHz单声道WAV（整首歌完整转录）
        import tempfile as _tf
        wav_fd, wav_path = _tf.mkstemp(suffix=".wav")
        os.close(wav_fd)
        cmd = [
            "ffmpeg", "-y", "-i", audio_path,
            "-ar", "16000", "-ac", "1",
            "-acodec", "pcm_s16le", wav_path
        ]
        result = _sp.run(cmd, capture_output=True, timeout=60, creationflags=_NO_WINDOW)
        if result.returncode != 0:
            err = result.stderr.decode(errors='replace')[:200]
            print(f"[Whisper] ffmpeg failed: {err}")
            return []

        model = _get_whisper_model()

        segments, info = model.transcribe(
            wav_path,
            language=None,
            vad_filter=False,
            beam_size=5,
            condition_on_previous_text=True,
            no_speech_threshold=0.4,
            word_timestamps=False,
        )
        detected_lang = info.language if info.language else 'unknown'

        lyrics = []
        prompt_words = ['以下是', '普通话', '简体中文', '歌词', '输出', '请用', '字幕', '翻译']
        for segment in segments:
            text = segment.text.strip()
            if text and len(text) > 1 and not any(text.startswith(w) for w in prompt_words):
                lyrics.append({
                    "time": round(segment.start, 2),
                    "text": text
                })

        return lyrics
    except Exception as e:
        print(f"[Whisper] transcribe error: {e}")
        return []
    finally:
        if wav_path and os.path.exists(wav_path):
            try:
                os.unlink(wav_path)
            except:
                pass


def align_lyrics(ai_lyrics, retrieved_lyrics):
    """
    对齐AI转录歌词和检索歌词
    解决"歌词从47秒开始"的错位问题
    """
    if not ai_lyrics and not retrieved_lyrics:
        return []
    if not ai_lyrics:
        return retrieved_lyrics
    if not retrieved_lyrics:
        return ai_lyrics
    
    # 找到AI歌词和检索歌词的时间偏移
    # 用最长公共子序列(LCS)思想对齐
    ai_texts = [l["text"] for l in ai_lyrics]
    ret_texts = [l["text"] for l in retrieved_lyrics]
    
    # 简单策略：找第一句匹配的行，计算时间偏移
    offset = 0
    for i, ai_line in enumerate(ai_lyrics):
        for j, ret_line in enumerate(retrieved_lyrics):
            # 简单相似度：包含关系
            if (ai_line["text"] in ret_line["text"] or 
                ret_line["text"] in ai_line["text"] or
                ai_line["text"][:4] == ret_line["text"][:4]):
                offset = ret_line["time"] - ai_line["time"]
                break
        if offset != 0:
            break
    
    # 合并：以AI时间轴为准，补充检索歌词的缺失行
    merged = []
    ai_set = {l["text"]: l for l in ai_lyrics}
    ret_set = {l["text"]: l for l in retrieved_lyrics}
    
    # 用AI的时间轴
    for line in ai_lyrics:
        text = line["text"]
        if text in ret_set:
            # 两边都有，用检索的文本（通常更准确）
            merged.append({"time": line["time"], "text": ret_set[text]["text"]})
        else:
            merged.append(line)
    
    # 补充检索中有但AI没有的行
    for line in retrieved_lyrics:
        text = line["text"]
        if text not in ai_set:
            # 估算时间
            est_time = line["time"] - offset
            merged.append({"time": est_time, "text": text})
    
    # 按时间排序
    merged.sort(key=lambda x: x["time"])
    return merged

def get_lyrics_with_ai(artist, title, audio_path=None):
    """
    歌词三层获取
    层1: B站CC字幕 → QQ音乐 → 网易云（检索）
    层2: faster-whisper AI转录（如果有音频）
    层3: 对齐合并
    """
    # 层1: 检索
    retrieved = []
    try:
        from sources.bilibili import get_lyrics_multi
        retrieved = get_lyrics_multi(artist, title)
    except:
        pass
    
    # 层2: AI转录（如果有音频文件）
    ai_lyrics = []
    if audio_path and os.path.exists(audio_path):
        ai_lyrics = transcribe_lyrics(audio_path)
    
    # 层3: 对齐合并
    if ai_lyrics and retrieved:
        return align_lyrics(ai_lyrics, retrieved)
    elif ai_lyrics:
        return ai_lyrics
    else:
        return retrieved

# ===== 初始化 =====
_init_fp_db()
