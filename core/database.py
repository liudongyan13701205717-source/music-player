import sqlite3
import os
import json
import datetime

from core.paths import db_path as _default_db_path

# 数据库路径支持环境变量覆盖（测试/多实例用），默认 data/favorites.db
DB_PATH = _default_db_path()
# 父目录不存在时自动创建（桌面版/安卓首次运行场景）
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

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
    # 旧库的 users/sessions/login_attempts/verification_codes 表不再创建，
    # 也不删除旧数据（公开版无用户登录，个人数据按 user_id 字符串分桶）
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
        duration REAL DEFAULT 0.0,
        user_id TEXT DEFAULT 'default',
        played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_play_stats_song ON play_stats(song_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_play_stats_user ON play_stats(user_id, played_at)")
    try:
        c.execute("CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id, added_at)")
    except sqlite3.OperationalError:
        pass  # 旧库 favorites 表缺列时跳过（不影响主流程）
    # 迁移：为旧数据库添加 play_stats.duration 列（B-3 播放统计扩展）
    try:
        c.execute("ALTER TABLE play_stats ADD COLUMN duration REAL DEFAULT 0.0")
    except Exception:
        pass  # 旧库无此列时跳过（不影响主流程）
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
    # 迁移：为 playlist_songs 添加 B-1 歌单歌曲富化列（旧库无 title/artist/cover_url/duration）
    try:
        conn.execute("ALTER TABLE playlist_songs ADD COLUMN title TEXT DEFAULT ''")
        conn.execute("ALTER TABLE playlist_songs ADD COLUMN artist TEXT DEFAULT ''")
        conn.execute("ALTER TABLE playlist_songs ADD COLUMN cover_url TEXT DEFAULT ''")
        conn.execute("ALTER TABLE playlist_songs ADD COLUMN duration INTEGER DEFAULT 0")
        conn.commit()
    except Exception:
        pass
    # === B-9 下载记录 ===
    c.execute("""CREATE TABLE IF NOT EXISTS download_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        device_id TEXT NOT NULL,
        song_id TEXT NOT NULL,
        title TEXT DEFAULT '',
        artist TEXT DEFAULT '',
        type TEXT DEFAULT 'mp3',
        size INTEGER DEFAULT 0,
        status TEXT DEFAULT 'done',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_dl_records_device ON download_records(device_id, created_at)")
    # === 应用设置（键值） ===
    c.execute("""CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    # === B-12 歌曲笔记与标签（设备ID分桶；device_id 存 _get_user_id_from_request 的桶值，
    #     与 favorites/play_stats 的 user_id 同源，仅列名随 download_records 惯例叫 device_id） ===
    c.execute("""CREATE TABLE IF NOT EXISTS song_notes (
        device_id TEXT DEFAULT 'default',
        song_id TEXT,
        note TEXT,
        updated_at TEXT,
        PRIMARY KEY(device_id, song_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS song_tags (
        device_id TEXT DEFAULT 'default',
        song_id TEXT,
        tag TEXT,
        PRIMARY KEY(device_id, song_id, tag)
    )""")
    # 主键已覆盖 (device_id, song_id) 查询；此索引服务跨歌的标签聚合（GROUP BY tag）
    c.execute("CREATE INDEX IF NOT EXISTS idx_song_tags_device_tag ON song_tags(device_id, tag)")
    conn.commit()
    conn.close()


# ===== 应用设置（键值） =====

def get_setting(key, default=None):
    conn = get_db()
    try:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default
    except Exception:  # noqa: BLE001 — 表尚未建立
        return default
    finally:
        conn.close()


def set_setting(key, value):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO app_settings (key, value, updated_at) VALUES (?,?,CURRENT_TIMESTAMP) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
            (key, str(value)))
        conn.commit()
    finally:
        conn.close()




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

# ===== 认领 default 桶（未登录时期数据一次性转移到设备ID） =====
def count_default_bucket():
    """统计 default 桶各表条数（favorites/playlists/play_stats）"""
    conn = get_db()
    try:
        return {
            "favorites": conn.execute("SELECT COUNT(*) FROM favorites WHERE user_id='default'").fetchone()[0],
            "playlists": conn.execute("SELECT COUNT(*) FROM playlists WHERE user_id='default'").fetchone()[0],
            "play_stats": conn.execute("SELECT COUNT(*) FROM play_stats WHERE user_id='default'").fetchone()[0],
        }
    finally:
        conn.close()

def claim_default_bucket(target_user_id):
    """把 default 桶数据转移到目标设备ID；返回各表转移条数。幂等：桶空时全 0。
    - favorites：目标设备已有同 song_id 的跳过（删除 default 副本，不计入转移数）。
    - playlists：目标设备已有同名歌单的删除 default 副本并把歌曲并入（INSERT OR IGNORE），不计入转移数；
      否则整单转移。先到先得：多设备同时认领会把同一份数据转给第一个调用者。"""
    conn = get_db()
    try:
        moved = {"favorites": 0, "playlists": 0, "play_stats": 0}
        existing = {r["id"] for r in conn.execute(
            "SELECT id FROM favorites WHERE user_id=?", (target_user_id,)).fetchall()}
        for r in conn.execute("SELECT id FROM favorites WHERE user_id='default'").fetchall():
            if r["id"] in existing:
                conn.execute("DELETE FROM favorites WHERE user_id='default' AND id=?", (r["id"],))
                continue
            conn.execute("UPDATE favorites SET user_id=? WHERE user_id='default' AND id=?",
                         (target_user_id, r["id"]))
            moved["favorites"] += 1
        pl_existing = {r["name"] for r in conn.execute(
            "SELECT name FROM playlists WHERE user_id=?", (target_user_id,)).fetchall()}
        for r in conn.execute("SELECT id, name FROM playlists WHERE user_id='default'").fetchall():
            if r["name"] in pl_existing:
                conn.execute("""INSERT OR IGNORE INTO playlist_songs (playlist_id, song_id, position)
                    SELECT (SELECT id FROM playlists WHERE user_id=? AND name=?),
                           song_id, position
                    FROM playlist_songs WHERE playlist_id=?""",
                    (target_user_id, r["name"], r["id"]))
                conn.execute("DELETE FROM playlists WHERE id=? AND user_id='default'", (r["id"],))
                continue
            conn.execute("UPDATE playlists SET user_id=? WHERE id=?", (target_user_id, r["id"]))
            moved["playlists"] += 1
        n = conn.execute("SELECT COUNT(*) FROM play_stats WHERE user_id='default'").fetchone()[0]
        if n:
            conn.execute("UPDATE play_stats SET user_id=? WHERE user_id='default'", (target_user_id,))
            moved["play_stats"] = n
        conn.commit()
        return moved
    finally:
        conn.close()

# === 用户认证 ===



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

def delete_cached_lyrics(bvid):
    """删除指定 bvid 的歌词缓存（用户反馈错词后触发重搜）；返回是否删了行。"""
    conn = get_db()
    try:
        cur = conn.execute("DELETE FROM lyrics_cache WHERE bvid=?", (bvid,))
        conn.commit()
        return cur.rowcount > 0
    except:
        return False
    finally:
        conn.close()

def record_play(song_id, title="", artist="", cover_url="", duration=0.0, user_id=None):
    try:
        conn = get_db()
        uid = str(user_id) if user_id else "default"
        # 毫秒级时间戳：同秒内多次播放的先后顺序也可区分（CURRENT_TIMESTAMP只有秒级）
        played_at = datetime.datetime.now().isoformat(sep=" ", timespec="milliseconds")
        conn.execute("INSERT INTO play_stats (song_id, title, artist, cover_url, duration, user_id, played_at) VALUES (?,?,?,?,?,?,?)",
            (song_id, title, artist, cover_url, float(duration or 0), uid, played_at))
        conn.commit()
        conn.close()
    except:
        pass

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

# ===== B-1 个人歌单 =====
def get_playlists(user_id="default"):
    conn = get_db()
    try:
        rows = conn.execute(
            """SELECT p.id, p.name, p.created_at,
                      (SELECT COUNT(*) FROM playlist_songs s WHERE s.playlist_id = p.id) AS song_count
               FROM playlists p WHERE p.user_id=? ORDER BY p.created_at DESC""",
            (str(user_id),)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def create_playlist(user_id, name):
    conn = get_db()
    try:
        cur = conn.execute("INSERT INTO playlists (name, user_id) VALUES (?,?)", (str(name), str(user_id)))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()

def _own_playlist(conn, pid, user_id):
    return conn.execute("SELECT 1 FROM playlists WHERE id=? AND user_id=?", (int(pid), str(user_id))).fetchone() is not None

def rename_playlist(pid, user_id, name):
    conn = get_db()
    try:
        if not _own_playlist(conn, pid, user_id):
            return False
        conn.execute("UPDATE playlists SET name=? WHERE id=? AND user_id=?", (str(name), int(pid), str(user_id)))
        conn.commit()
        return True
    finally:
        conn.close()

def delete_playlist(pid, user_id):
    conn = get_db()
    try:
        if not _own_playlist(conn, pid, user_id):
            return False
        conn.execute("DELETE FROM playlist_songs WHERE playlist_id=?", (int(pid),))
        conn.execute("DELETE FROM playlists WHERE id=? AND user_id=?", (int(pid), str(user_id)))
        conn.commit()
        return True
    finally:
        conn.close()

def get_playlist_songs(pid, user_id):
    conn = get_db()
    try:
        if not _own_playlist(conn, pid, user_id):
            return None
        rows = conn.execute(
            """SELECT song_id, title, artist, cover_url, duration, position
               FROM playlist_songs WHERE playlist_id=? ORDER BY position ASC""",
            (int(pid),)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

def add_playlist_song(pid, user_id, song):
    conn = get_db()
    try:
        if not _own_playlist(conn, pid, user_id):
            return False
        pos = conn.execute("SELECT COALESCE(MAX(position)+1, 0) FROM playlist_songs WHERE playlist_id=?",
                           (int(pid),)).fetchone()[0]
        conn.execute(
            """INSERT OR IGNORE INTO playlist_songs (playlist_id, song_id, title, artist, cover_url, duration, position)
               VALUES (?,?,?,?,?,?,?)""",
            (int(pid), str(song.get("id", "")), str(song.get("title", "")), str(song.get("artist", "")),
             str(song.get("cover_url", "")), song.get("duration", 0), pos))
        conn.commit()
        return True
    finally:
        conn.close()

def remove_playlist_song(pid, user_id, song_id):
    conn = get_db()
    try:
        if not _own_playlist(conn, pid, user_id):
            return False
        conn.execute("DELETE FROM playlist_songs WHERE playlist_id=? AND song_id=?", (int(pid), str(song_id)))
        conn.commit()
        return True
    finally:
        conn.close()

def reorder_playlist(pid, user_id, positions):
    conn = get_db()
    try:
        if not _own_playlist(conn, pid, user_id):
            return False
        for i, sid in enumerate(positions):
            conn.execute("UPDATE playlist_songs SET position=? WHERE playlist_id=? AND song_id=?", (i, int(pid), str(sid)))
        conn.commit()
        return True
    finally:
        conn.close()


# ===== B-9 下载记录 CRUD =====

def add_download_record(device_id, song_id, title="", artist="", dl_type="mp3", size=0, status="done"):
    """插入一条下载记录，返回新记录 id。created_at 用本地时间（与 play_stats.played_at 一致；
    不用 SQLite 的 CURRENT_TIMESTAMP，那是 UTC，界面上会差一个时区）"""
    conn = get_db()
    try:
        created = datetime.datetime.now().isoformat(sep=" ", timespec="seconds")
        cur = conn.execute(
            "INSERT INTO download_records (device_id, song_id, title, artist, type, size, status, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (str(device_id or "default"), song_id, title, artist, dl_type, int(size or 0), status, created))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_download_records(device_id, limit=200):
    """本设备下载记录（新→旧）"""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, device_id, song_id, title, artist, type, size, status, created_at "
            "FROM download_records WHERE device_id=? ORDER BY created_at DESC, id DESC LIMIT ?",
            (str(device_id or "default"), int(limit))).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def delete_download_record(record_id, device_id):
    """按 id 删除本设备的一条下载记录（越权返回 False）"""
    conn = get_db()
    try:
        cur = conn.execute(
            "DELETE FROM download_records WHERE id=? AND device_id=?",
            (int(record_id), str(device_id or "default")))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def clear_download_records(device_id):
    """清空本设备下载记录，返回删除条数"""
    conn = get_db()
    try:
        cur = conn.execute("DELETE FROM download_records WHERE device_id=?", (str(device_id or "default"),))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


# ===== B-12 歌曲笔记与标签 CRUD（设备ID分桶） =====

def upsert_note(device_id, song_id, note):
    """写入/覆盖某设备某歌的笔记，返回 note dict。
    updated_at 用本地时间毫秒（与 play_stats.played_at 一致，CURRENT_TIMESTAMP 是 UTC 会差时区）"""
    uid = str(device_id or "default")
    updated = datetime.datetime.now().isoformat(sep=" ", timespec="milliseconds")
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO song_notes (device_id, song_id, note, updated_at) VALUES (?,?,?,?)",
            (uid, song_id, note, updated))
        conn.commit()
        return {"device_id": uid, "song_id": song_id, "note": note, "updated_at": updated}
    finally:
        conn.close()


def get_notes(device_id, song_id=None):
    """某设备的笔记列表（新→旧）；song_id 给定时只返回该歌（0 或 1 条）"""
    conn = get_db()
    try:
        uid = str(device_id or "default")
        if song_id:
            rows = conn.execute(
                "SELECT device_id, song_id, note, updated_at FROM song_notes "
                "WHERE device_id=? AND song_id=?", (uid, str(song_id))).fetchall()
        else:
            rows = conn.execute(
                "SELECT device_id, song_id, note, updated_at FROM song_notes "
                "WHERE device_id=? ORDER BY updated_at DESC", (uid,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def delete_note(device_id, song_id):
    """删除某设备某歌的笔记；不存在返回 False（端点仍回 success）"""
    conn = get_db()
    try:
        cur = conn.execute("DELETE FROM song_notes WHERE device_id=? AND song_id=?",
                           (str(device_id or "default"), str(song_id)))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def add_tag(device_id, song_id, tag):
    """给某设备某歌添加标签（须已规范化），重复幂等；返回该歌当前标签列表（按添加顺序）"""
    conn = get_db()
    try:
        uid = str(device_id or "default")
        conn.execute("INSERT OR IGNORE INTO song_tags (device_id, song_id, tag) VALUES (?,?,?)",
                     (uid, str(song_id), tag))
        conn.commit()
        rows = conn.execute(
            "SELECT tag FROM song_tags WHERE device_id=? AND song_id=? ORDER BY rowid",
            (uid, str(song_id))).fetchall()
        return [r["tag"] for r in rows]
    finally:
        conn.close()


def remove_tag(device_id, song_id, tag):
    """移除某设备某歌的一个标签；不存在返回 False（端点仍回 success）"""
    conn = get_db()
    try:
        cur = conn.execute("DELETE FROM song_tags WHERE device_id=? AND song_id=? AND tag=?",
                           (str(device_id or "default"), str(song_id), tag))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def list_tags(device_id, song_id=None):
    """song_id 给定：该歌标签字符串列表（按添加顺序）；
    否则全设备聚合 [{tag, count, song_ids}]，count 降序、tag 升序（供标签筛选 chips）"""
    conn = get_db()
    try:
        if song_id:
            rows = conn.execute(
                "SELECT tag FROM song_tags WHERE device_id=? AND song_id=? ORDER BY rowid",
                (str(device_id or "default"), str(song_id))).fetchall()
            return [r["tag"] for r in rows]
        rows = conn.execute(
            "SELECT tag, song_id FROM song_tags WHERE device_id=?",
            (str(device_id or "default"),)).fetchall()
        agg = {}
        for r in rows:
            entry = agg.setdefault(r["tag"], {"tag": r["tag"], "count": 0, "song_ids": []})
            entry["count"] += 1
            entry["song_ids"].append(r["song_id"])
        return sorted(agg.values(), key=lambda e: (-e["count"], e["tag"]))
    finally:
        conn.close()


# ===== 一键清空（按设备桶；返回删除条数）=====
def clear_favorites(user_id="default"):
    conn = get_db()
    try:
        n = conn.execute("DELETE FROM favorites WHERE user_id=?", (str(user_id),)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def clear_playlists(user_id="default"):
    conn = get_db()
    try:
        pids = [r[0] for r in conn.execute("SELECT id FROM playlists WHERE user_id=?", (str(user_id),)).fetchall()]
        n = 0
        for pid in pids:
            conn.execute("DELETE FROM playlist_songs WHERE playlist_id=?", (pid,))
        n = conn.execute("DELETE FROM playlists WHERE user_id=?", (str(user_id),)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def clear_play_history(user_id="default"):
    conn = get_db()
    try:
        n = conn.execute("DELETE FROM play_stats WHERE user_id=?", (str(user_id),)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def clear_notes(user_id="default"):
    conn = get_db()
    try:
        n = conn.execute("DELETE FROM song_notes WHERE device_id=?", (str(user_id),)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def clear_tags(user_id="default"):
    conn = get_db()
    try:
        n = conn.execute("DELETE FROM song_tags WHERE device_id=?", (str(user_id),)).rowcount
        conn.commit()
        return n
    finally:
        conn.close()
