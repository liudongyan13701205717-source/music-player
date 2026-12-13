import sqlite3
import os
import hashlib
import hmac
import json
import datetime
import secrets
import bcrypt

# 数据库路径支持环境变量覆盖（测试/多实例用），默认 data/favorites.db
DB_PATH = os.environ.get("MUSIC_DB_PATH") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "favorites.db"
)

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS favorites (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        artist TEXT,
        album TEXT,
        duration INTEGER,
        cover_url TEXT,
        play_url TEXT,
        platform TEXT,
        platform_name TEXT,
        added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        extra_data TEXT,
        user_id TEXT DEFAULT 'default'
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS playlists (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        user_id TEXT DEFAULT 'default',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS playlist_songs (
        playlist_id INTEGER,
        song_id TEXT,
        position INTEGER,
        UNIQUE(playlist_id, song_id),
        FOREIGN KEY (playlist_id) REFERENCES playlists(id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS verification_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL,
        code TEXT NOT NULL,
        expires_at REAL NOT NULL,
        used INTEGER DEFAULT 0
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    # === 安全加固: 会话令牌 ===
    c.execute("""CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        expires_at TIMESTAMP NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id)
    )""")
    # === 安全加固: 登录失败记录（防暴力破解） ===
    c.execute("""CREATE TABLE IF NOT EXISTS login_attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        identifier TEXT NOT NULL,
        attempt_time REAL NOT NULL,
        success INTEGER DEFAULT 0
    )""")
    # 添加索引
    c.execute("CREATE INDEX IF NOT EXISTS idx_login_attempts ON login_attempts(identifier, attempt_time)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sessions_token ON sessions(token)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at)")
    # === 歌词AI缓存 ===
    c.execute("""CREATE TABLE IF NOT EXISTS lyrics_cache (
        bvid TEXT PRIMARY KEY,
        aid TEXT,
        title TEXT,
        artist TEXT,
        lyrics_json TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_lyrics_cache_bvid ON lyrics_cache(bvid)")
    # === 播放统计 ===
    c.execute("""CREATE TABLE IF NOT EXISTS play_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        song_id TEXT NOT NULL,
        title TEXT,
        artist TEXT,
        cover_url TEXT,
        user_id TEXT DEFAULT 'default',
        played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_play_stats_song ON play_stats(song_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_play_stats_user ON play_stats(user_id, played_at)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id, added_at)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_verification_codes_email ON verification_codes(email)")
    # === 下载软件库 ===
    c.execute("""CREATE TABLE IF NOT EXISTS downloads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT,
        platform TEXT NOT NULL,
        download_url TEXT NOT NULL,
        file_size TEXT,
        file_hash TEXT,
        icon_url TEXT,
        category TEXT DEFAULT 'tool',
        sort_order INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    # 迁移：为旧数据库添加 cover_url 列
    try:
        c.execute("ALTER TABLE play_stats ADD COLUMN cover_url TEXT")
    except:
        pass
    # 迁移：为旧数据库添加 play_stats.user_id 列
    try:
        c.execute("ALTER TABLE play_stats ADD COLUMN user_id TEXT DEFAULT 'default'")
    except:
        pass
    # 迁移：为旧数据库添加 playlists.user_id 列
    try:
        c.execute("ALTER TABLE playlists ADD COLUMN user_id TEXT DEFAULT 'default'")
    except:
        pass
    # === 密码迁移: 旧 SHA256 → bcrypt ===
    _migrate_passwords_to_bcrypt(c)
    conn.commit()
    conn.close()

def _migrate_passwords_to_bcrypt(cursor):
    """将旧的SHA256密码迁移到bcrypt"""
    rows = cursor.execute("SELECT id, password_hash FROM users").fetchall()
    for row in rows:
        pw = row["password_hash"]
        # SHA256哈希是64字符hex，bcrypt以$2b$开头
        if len(pw) == 64 and all(c in "0123456789abcdef" for c in pw) and not pw.startswith("$"):
            try:
                # 无法从SHA256逆推出密码，标记为需要重置
                cursor.execute("UPDATE users SET password_hash=? WHERE id=?", 
                    ("NEED_RESET:" + pw, row["id"]))
            except:
                pass

def _hash_password(password):
    """bcrypt密码哈希（rounds=11：安全性与12几乎无差，速度约2倍）"""
    rounds = int(os.environ.get("MUSIC_BCRYPT_ROUNDS", "11"))
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt(rounds=rounds)).decode('utf-8')

def _verify_password(password, hashed):
    """验证密码（兼容旧SHA256）"""
    if hashed.startswith("NEED_RESET:"):
        old_sha = hashed.split(":", 1)[1]
        test = hashlib.sha256(password.encode()).hexdigest()
        if hmac.compare_digest(test, old_sha):
            return True  # 旧密码匹配，但需要更新
    if hashed.startswith("$2b$"):
        return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))
    # 旧格式SHA256
    return hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(), hashed)

# === 会话管理 ===
def create_session(user_id, expires_hours=168):
    """创建会话令牌（默认7天）"""
    conn = get_db()
    try:
        token = secrets.token_urlsafe(48)
        expires = datetime.datetime.now() + datetime.timedelta(hours=expires_hours)
        conn.execute("INSERT OR REPLACE INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires.isoformat()))
        conn.commit()
        return token
    finally:
        conn.close()

def validate_session(token):
    """验证会话令牌，返回user_id或None"""
    if not token:
        return None
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT user_id, expires_at FROM sessions WHERE token=?",
            (token,)
        ).fetchone()
        if not row:
            return None
        expires = datetime.datetime.fromisoformat(row["expires_at"])
        if datetime.datetime.now() > expires:
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
            conn.commit()
            return None
        return row["user_id"]
    finally:
        conn.close()

def destroy_session(token):
    """销毁会话"""
    conn = get_db()
    try:
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        conn.commit()
    finally:
        conn.close()

def destroy_all_sessions(user_id):
    """销毁用户所有会话"""
    conn = get_db()
    try:
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.commit()
    finally:
        conn.close()

# === 暴力破解防护 ===
def check_login_rate(identifier, max_attempts=5, window_minutes=15):
    """检查登录尝试频率"""
    conn = get_db()
    try:
        cutoff = (datetime.datetime.now() - datetime.timedelta(minutes=window_minutes)).timestamp()
        count = conn.execute(
            "SELECT COUNT(*) as cnt FROM login_attempts WHERE identifier=? AND attempt_time > ? AND success=0",
            (identifier, cutoff)
        ).fetchone()["cnt"]
        return count < max_attempts
    finally:
        conn.close()

def record_login_attempt(identifier, success):
    """记录登录尝试"""
    conn = get_db()
    try:
        conn.execute("INSERT INTO login_attempts (identifier, attempt_time, success) VALUES (?, ?, ?)",
            (identifier, datetime.datetime.now().timestamp(), 1 if success else 0))
        conn.commit()
    finally:
        conn.close()

# === 收藏（per-user） ===
def add_favorite(song, user_id="default"):
    conn = get_db()
    try:
        conn.execute("""INSERT OR REPLACE INTO favorites
            (id, title, artist, album, duration, cover_url, play_url, platform, platform_name, extra_data, user_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (song.get("id",""), song.get("title",""), song.get("artist",""),
             song.get("album",""), song.get("duration",0), song.get("cover_url",""),
             song.get("play_url",""), song.get("platform",""), song.get("platform_name",""),
             json.dumps(song), str(user_id)))
        conn.commit()
        return True
    except:
        return False
    finally:
        conn.close()

def remove_favorite(song_id, user_id="default"):
    conn = get_db()
    try:
        conn.execute("DELETE FROM favorites WHERE id=? AND user_id=?", (song_id, str(user_id)))
        conn.commit()
        return True
    except:
        return False
    finally:
        conn.close()

def get_favorites(user_id="default"):
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM favorites WHERE user_id=? ORDER BY added_at DESC", (str(user_id),)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def is_favorite(song_id, user_id="default"):
    conn = get_db()
    try:
        row = conn.execute("SELECT 1 FROM favorites WHERE id=? AND user_id=?", (song_id, str(user_id))).fetchone()
        return row is not None
    finally:
        conn.close()

# === 用户认证 ===
def register_user(email, password):
    conn = get_db()
    try:
        existing = conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone()
        if existing:
            # 不泄露邮箱是否已注册：和注册失败相同错误
            return {"success": False, "error": "注册失败，请检查邮箱和密码"}
        if len(password) < 6:
            return {"success": False, "error": "密码至少6位"}
        pw_hash = _hash_password(password)
        conn.execute("INSERT INTO users (email, password_hash) VALUES (?, ?)", (email, pw_hash))
        conn.commit()
        user_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return {"success": True, "user_id": user_id}
    except sqlite3.IntegrityError:
        # 不泄露重复注册
        return {"success": False, "error": "注册失败，请检查邮箱和密码"}
    finally:
        conn.close()

def login_user(email, password):
    conn = get_db()
    try:
        # 速率检查
        if not check_login_rate(email):
            return {"success": False, "error": "登录尝试过多，请15分钟后再试"}
        user = conn.execute("SELECT id, email, password_hash FROM users WHERE email=?", (email,)).fetchone()
        if not user:
            record_login_attempt(email, False)
            return {"success": False, "error": "邮箱或密码错误"}
        if not _verify_password(password, user["password_hash"]):
            record_login_attempt(email, False)
            return {"success": False, "error": "邮箱或密码错误"}
        # 密码升级：旧SHA256匹配时自动升级为bcrypt
        if not user["password_hash"].startswith("$2b$"):
            new_hash = _hash_password(password)
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (new_hash, user["id"]))
            conn.commit()
        record_login_attempt(email, True)
        token = create_session(user["id"])
        return {"success": True, "user_id": user["id"], "email": user["email"], "token": token}
    finally:
        conn.close()

def delete_user_by_email(email):
    conn = get_db()
    try:
        user = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if not user:
            return {"success": False, "error": "用户不存在"}
        uid = user["id"]
        # 清理所有关联数据
        conn.execute("DELETE FROM favorites WHERE user_id=?", (str(uid),))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        conn.execute("DELETE FROM login_attempts WHERE identifier=?", (email,))
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
        conn.commit()
        return {"success": True}
    finally:
        conn.close()

# ===== 歌词缓存 =====
def get_cached_lyrics(bvid):
    """从缓存获取歌词"""
    conn = get_db()
    try:
        row = conn.execute("SELECT lyrics_json FROM lyrics_cache WHERE bvid=?", (bvid,)).fetchone()
        if row:
            import json
            return json.loads(row["lyrics_json"])
    except:
        pass
    finally:
        conn.close()
    return None

def save_cached_lyrics(bvid, aid, title, artist, lyrics):
    """保存歌词到缓存"""
    import json
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO lyrics_cache (bvid, aid, title, artist, lyrics_json) VALUES (?,?,?,?,?)",
            (bvid, aid or "", title or "", artist or "", json.dumps(lyrics, ensure_ascii=False))
        )
        conn.commit()
    except:
        pass
    finally:
        conn.close()

def record_play(song_id, title="", artist="", cover_url="", user_id=None):
    try:
        conn = get_db()
        uid = str(user_id) if user_id else "default"
        conn.execute("INSERT INTO play_stats (song_id, title, artist, cover_url, user_id) VALUES (?,?,?,?,?)",
            (song_id, title, artist, cover_url, uid))
        conn.commit()
        conn.close()
    except:
        pass

def get_stats():
    conn = get_db()
    try:
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_plays = conn.execute("SELECT COUNT(*) FROM play_stats").fetchone()[0]
        today_plays = conn.execute("SELECT COUNT(*) FROM play_stats WHERE date(played_at)=date('now')").fetchone()[0]
        cache_count = conn.execute("SELECT COUNT(*) FROM lyrics_cache").fetchone()[0]
        unique_songs = conn.execute("SELECT COUNT(DISTINCT song_id) FROM play_stats").fetchone()[0]
        top_songs = conn.execute("SELECT song_id, title, artist, COUNT(*) as c FROM play_stats GROUP BY song_id ORDER BY c DESC LIMIT 10").fetchall()
        recent_plays = conn.execute("SELECT song_id, title, artist, MAX(played_at) as t FROM play_stats GROUP BY song_id ORDER BY t DESC LIMIT 10").fetchall()
        return {
            "total_users": total_users,
            "total_plays": total_plays,
            "today_plays": today_plays,
            "cache_count": cache_count,
            "unique_songs": unique_songs,
            "top_songs": [dict(r) for r in top_songs],
            "recent_plays": [dict(r) for r in recent_plays]
        }
    finally:
        conn.close()

def reset_user_password(email, new_password):
    conn = get_db()
    try:
        user = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if not user:
            return {"success": False, "error": "该邮箱未注册"}
        pw_hash = _hash_password(new_password)
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (pw_hash, user["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        conn.commit()
        return {"success": True}
    finally:
        conn.close()

# ===== 每日推荐 =====
def get_daily_recommendations(user_id=None, limit=20):
    """每日推荐：基于用户听歌偏好推荐相似歌曲（不是返回常听/收藏的歌本身）"""
    conn = get_db()
    try:
        songs = []
        seen = set()
        uid = str(user_id) if user_id else None
        
        if uid:
            # 1. 获取用户常听的歌曲（用于分析偏好）
            user_plays = conn.execute(
                "SELECT song_id, MAX(title) as title, MAX(artist) as artist FROM play_stats WHERE user_id=? GROUP BY song_id ORDER BY COUNT(*) DESC LIMIT ?",
                (uid, limit * 2)
            ).fetchall()
            
            if user_plays:
                # 2. 提取偏好关键词（歌手名 + 标题中的常见词）
                favorite_artists = set()
                favorite_title_keywords = set()
                for r in user_plays:
                    # 提取歌手名
                    if r["artist"]:
                        artist = r["artist"].strip()
                        if artist:
                            favorite_artists.add(artist)
                    # 提取标题关键词（去掉常见修饰词）
                    if r["title"]:
                        for word in r["title"].split(' '):
                            word = word.strip('-·【】[]（）()《》')
                            if len(word) >= 2:
                                favorite_title_keywords.add(word)
                
                # 3. 找出用户听过的歌曲列表
                user_song_ids = {r["song_id"] for r in user_plays if r["song_id"]}
                
                if favorite_artists:
                    # 4. 推荐相似歌手的热门歌曲（基于全站播放统计）
                    # 从全站热门中找来自相似歌手的歌曲
                    placeholders = ",".join(["?"] * len(favorite_artists))
                    similar_rows = conn.execute(
                        f"""SELECT song_id, MAX(title) as title, MAX(artist) as artist, 
                                   MAX(cover_url) as cover_url, COUNT(*) as plays 
                            FROM play_stats 
                            WHERE artist IN ({placeholders}) 
                              AND song_id NOT IN (
                                  SELECT song_id FROM play_stats WHERE user_id=?
                              )
                            GROUP BY song_id 
                            ORDER BY plays DESC LIMIT ?""",
                        tuple(favorite_artists) + (uid, limit // 2)
                    ).fetchall()
                    
                    for r in similar_rows:
                        if r["song_id"] and r["song_id"] not in seen:
                            seen.add(r["song_id"])
                            songs.append({
                                "id": r["song_id"],
                                "title": r["title"] or "",
                                "artist": r["artist"] or "",
                                "cover_url": r["cover_url"] or "",
                                "plays": r["plays"],
                                "reason": "猜你喜欢"
                            })
                
                # 5. 标题关键词相似推荐
                if favorite_title_keywords and len(songs) < limit:
                    for kw in favorite_title_keywords:
                        if len(songs) >= limit:
                            break
                        kw_rows = conn.execute(
                            """SELECT song_id, MAX(title) as title, MAX(artist) as artist, 
                                      MAX(cover_url) as cover_url, COUNT(*) as plays 
                               FROM play_stats 
                               WHERE title LIKE ? 
                                 AND song_id NOT IN (
                                     SELECT song_id FROM play_stats WHERE user_id=?
                                 )
                               GROUP BY song_id 
                               ORDER BY plays DESC LIMIT 3""",
                            (f"%{kw}%", uid)
                        ).fetchall()
                        for r in kw_rows:
                            if r["song_id"] and r["song_id"] not in seen:
                                seen.add(r["song_id"])
                                songs.append({
                                    "id": r["song_id"],
                                    "title": r["title"] or "",
                                    "artist": r["artist"] or "",
                                    "cover_url": r["cover_url"] or "",
                                    "plays": r["plays"],
                                    "reason": "猜你喜欢"
                                })
            
            # 6. 推荐用户收藏的相似歌曲（不是收藏本身，而是收藏歌手的其他歌）
            if len(songs) < limit:
                fav_artists = conn.execute(
                    "SELECT DISTINCT artist FROM favorites WHERE user_id=? AND artist!=''",
                    (uid,)
                ).fetchall()
                fav_artist_names = [r["artist"] for r in fav_artists]
                if fav_artist_names:
                    placeholders = ",".join(["?"] * len(fav_artist_names))
                    extra_rows = conn.execute(
                        f"""SELECT song_id, MAX(title) as title, MAX(artist) as artist, 
                                   MAX(cover_url) as cover_url, COUNT(*) as plays 
                            FROM play_stats 
                            WHERE artist IN ({placeholders}) 
                              AND song_id NOT IN (
                                  SELECT song_id FROM play_stats WHERE user_id=?
                              )
                            GROUP BY song_id 
                            ORDER BY plays DESC LIMIT ?""",
                        tuple(fav_artist_names) + (uid, limit // 3)
                    ).fetchall()
                    for r in extra_rows:
                        if r["song_id"] and r["song_id"] not in seen:
                            seen.add(r["song_id"])
                            songs.append({
                                "id": r["song_id"],
                                "title": r["title"] or "",
                                "artist": r["artist"] or "",
                                "cover_url": r["cover_url"] or "",
                                "plays": r["plays"],
                                "reason": "收藏歌手新推"
                            })
        
        # 7. 不补充全站热门（用户要求每日推荐纯基于个人历史记录和收藏）
        # 如果个性化推荐不够，直接返回已有结果，让用户知道需要多听歌
        
        # 8. 为没有cover_url的歌曲补充封面
        missing_ids = [s["id"] for s in songs if not s.get("cover_url")]
        if missing_ids:
            placeholders = ",".join(["?"]*len(missing_ids))
            covers = conn.execute(
                f"SELECT id, cover_url FROM favorites WHERE id IN ({placeholders})",
                missing_ids
            ).fetchall()
            cover_map = {c["id"]: c["cover_url"] for c in covers if c["cover_url"]}
            for mid in missing_ids:
                if cover_map.get(mid, "") == "":
                    row = conn.execute(
                        "SELECT cover_url FROM play_stats WHERE song_id=? AND cover_url!='' ORDER BY played_at DESC LIMIT 1",
                        (mid,)
                    ).fetchone()
                    if row:
                        cover_map[mid] = row["cover_url"]
            for s in songs:
                if not s.get("cover_url"):
                    s["cover_url"] = cover_map.get(s["id"], "")
        
        return songs
    finally:
        conn.close()
