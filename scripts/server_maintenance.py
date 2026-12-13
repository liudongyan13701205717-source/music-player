#!/usr/bin/env python3
"""维护脚本：数据库备份 + 磁盘清理。由 crontab 每天执行。"""
import os
import sys
import shutil
import time
import datetime
import subprocess
import glob

PROJECT_DIR = "/opt/music-player"
DATA_DIR = os.path.join(PROJECT_DIR, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
DB_PATH = os.path.join(DATA_DIR, "favorites.db")
IMAGE_CACHE_DIR = os.path.join(DATA_DIR, "image_cache")
DOWNLOAD_DIR = os.path.join(PROJECT_DIR, "static", "downloads")
JS_DIR = os.path.join(PROJECT_DIR, "static", "js")

BACKUP_KEEP = 3           # 每次新备份后仅保留最近3份
IMAGE_CACHE_MAX_DAYS = 14 # 封面缓存保留14天
DOWNLOAD_MAX_MB = 500     # downloads目录上限500MB

def backup_db():
    if not os.path.exists(DB_PATH):
        print("SKIP backup: no db")
        return
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(BACKUP_DIR, f"favorites_{ts}.db")
    try:
        # 使用sqlite3在线备份（如果可用），否则文件复制
        try:
            import sqlite3
            src = sqlite3.connect(DB_PATH)
            dst = sqlite3.connect(dest)
            src.backup(dst)
            dst.close()
            src.close()
        except Exception:
            shutil.copy2(DB_PATH, dest)
        print(f"OK backup -> {dest} ({os.path.getsize(dest)} bytes)")
    except Exception as e:
        print(f"FAIL backup: {e}")
        return
    # 清理旧备份
    backups = sorted(glob.glob(os.path.join(BACKUP_DIR, "favorites_*.db")))
    while len(backups) > BACKUP_KEEP:
        old = backups.pop(0)
        try:
            os.remove(old)
            print(f"OK removed old backup {old}")
        except Exception as e:
            print(f"FAIL remove {old}: {e}")

def cleanup_image_cache():
    if not os.path.isdir(IMAGE_CACHE_DIR):
        print("SKIP image_cache: no dir")
        return
    now = time.time()
    cutoff = now - IMAGE_CACHE_MAX_DAYS * 86400
    removed = freed = 0
    for f in glob.glob(os.path.join(IMAGE_CACHE_DIR, "*")):
        if not os.path.isfile(f):
            continue
        try:
            if os.path.getmtime(f) < cutoff:
                freed += os.path.getsize(f)
                os.remove(f)
                removed += 1
        except Exception as e:
            print(f"FAIL remove {f}: {e}")
    print(f"OK image_cache: removed {removed} files, freed {freed/1024/1024:.1f}MB")

def cleanup_downloads():
    if not os.path.isdir(DOWNLOAD_DIR):
        print("SKIP downloads: no dir")
        return
    total = sum(os.path.getsize(os.path.join(DOWNLOAD_DIR, f)) for f in os.listdir(DOWNLOAD_DIR)
                if os.path.isfile(os.path.join(DOWNLOAD_DIR, f)))
    if total <= DOWNLOAD_MAX_MB * 1024 * 1024:
        print(f"OK downloads: {total/1024/1024:.1f}MB, under limit")
        return
    files = [(os.path.join(DOWNLOAD_DIR, f), os.path.getmtime(os.path.join(DOWNLOAD_DIR, f)))
             for f in os.listdir(DOWNLOAD_DIR)
             if os.path.isfile(os.path.join(DOWNLOAD_DIR, f))]
    files.sort(key=lambda x: x[1])
    for path, _ in files:
        if total <= DOWNLOAD_MAX_MB * 1024 * 1024:
            break
        try:
            total -= os.path.getsize(path)
            os.remove(path)
            print(f"OK removed {path}")
        except Exception as e:
            print(f"FAIL remove {path}: {e}")
    print(f"OK downloads: now {total/1024/1024:.1f}MB")

def cleanup_old_js():
    if not os.path.isdir(JS_DIR):
        print("SKIP js: no dir")
        return
    keep = {"app.v8.js", "qrcode.min.js"}
    for f in os.listdir(JS_DIR):
        path = os.path.join(JS_DIR, f)
        if not os.path.isfile(path) or f in keep:
            continue
        if f.startswith("app.v") or f.startswith("app-"):
            try:
                os.remove(path)
                print(f"OK removed old js {f}")
            except Exception as e:
                print(f"FAIL remove {f}: {e}")

def cleanup_db():
    """数据库膨胀治理：清理过期统计数据与失效会话"""
    import sqlite3
    if not os.path.exists(DB_PATH):
        print("SKIP db cleanup: no db")
        return
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10)
        conn.execute("PRAGMA busy_timeout=5000")
        c = conn.cursor()
        jobs = [
            ("play_stats 保留90天", "DELETE FROM play_stats WHERE played_at < datetime('now', '-90 days')"),
            ("login_attempts 保留30天", "DELETE FROM login_attempts WHERE attempt_time < strftime('%s','now','-30 days')"),
            ("sessions 已过期", "DELETE FROM sessions WHERE expires_at < datetime('now')"),
            ("payment_notifications 已处理超30天", "DELETE FROM payment_notifications WHERE status != 'pending' AND handled_at < datetime('now', '-30 days')"),
            ("lyrics_cache 保留180天", "DELETE FROM lyrics_cache WHERE created_at < datetime('now', '-180 days')"),
            ("verification_codes 已过期", "DELETE FROM verification_codes WHERE expires_at < (strftime('%s','now')*1.0)"),
            ("VACUUM 回收空间", "VACUUM"),
        ]
        for name, sql in jobs:
            try:
                before = conn.total_changes
                c.execute(sql)
                conn.commit()
                after = conn.total_changes
                if name == "VACUUM 回收空间":
                    sz = os.path.getsize(DB_PATH)
                    print(f"OK {name}: {sz/1024:.0f}KB")
                else:
                    print(f"OK {name} (deleted {after - before})")
            except Exception as e:
                print(f"FAIL {name}: {e}")
        conn.close()
    except Exception as e:
        print(f"FAIL db cleanup: {e}")

def main():
    print(f"=== maintenance {datetime.datetime.now().isoformat()} ===")
    backup_db()
    cleanup_image_cache()
    cleanup_downloads()
    cleanup_old_js()
    cleanup_db()
    print("=== done ===")

if __name__ == "__main__":
    main()
