# -*- coding: utf-8 -*-
"""部署第二批功能：付款通知、密码重置、M3U、PWA、预热、封面缓存头"""
import paramiko, sys, time
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)
sftp = s.open_sftp()
base = r'F:\音乐聚合器'

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

print('== 1 上传 ==')
sftp.put(f'{base}\\app_server.py', '/opt/music-player/app.py')
sftp.put(f'{base}\\core\\database.py', '/opt/music-player/core/database.py')
sftp.put(f'{base}\\scripts\\server_maintenance.py', '/opt/music-player/scripts/server_maintenance.py')
sftp.put(f'{base}\\web\\templates\\admin.html', '/opt/music-player/web/templates/admin.html')
sftp.put(f'{base}\\web\\templates\\index.html', '/opt/music-player/web/templates/index.html')
sftp.put(f'{base}\\static\\js\\app_server_latest.js', '/opt/music-player/static/js/app.v8.js')
sftp.put(f'{base}\\static\\manifest.webmanifest', '/opt/music-player/static/manifest.webmanifest')
sftp.put(f'{base}\\static\\sw.js', '/opt/music-player/static/sw.js')
print('  OK 8 files')

print('== 2 重启 ==')
print(scmd('systemctl restart gunicorn-music && echo RESTART_OK'))
time.sleep(4)
print(f"  gunicorn: {scmd('systemctl is-active gunicorn-music')}")

print('== 3 验证 ==')
print(scmd('curl -s -o /dev/null -w "manifest: %{http_code} (%{size_download}b)\\n" http://127.0.0.1/static/manifest.webmanifest'))
print(scmd('curl -s -o /dev/null -w "sw.js: %{http_code}\\n" http://127.0.0.1/static/sw.js'))
print(scmd('curl -s -o /dev/null -w "notify-paid 未登录: %{http_code}\\n" -X POST http://127.0.0.1/api/payment/notify-paid'))
print(scmd('curl -s -o /dev/null -w "admin notifications 未登录: %{http_code}\\n" http://127.0.0.1/api/admin/payment-notifications'))
print(scmd('curl -s -o /dev/null -w "export m3u 未登录: %{http_code}\\n" http://127.0.0.1/api/export/m3u'))
print(scmd('curl -s -D - -o /dev/null "http://127.0.0.1/api/image/proxy?url=" | grep -i cache-control || echo "proxy header check skip"'))
table_cmd = "python3 -c \"import sqlite3;c=sqlite3.connect('/opt/music-player/data/favorites.db');print([r[0] for r in c.execute(\\\"SELECT name FROM sqlite_master WHERE type='table' AND name='payment_notifications'\\\")])\""
print(f"  新表: {scmd(table_cmd)}")
print(f"  预热日志: {scmd('journalctl -u gunicorn-music --since 3 min --no-pager | grep -i prewarm | tail -3 || echo 暂无(启动后15秒)')}")

print('== 4 维护脚本试跑(含DB清理) ==')
print(scmd('python3 /opt/music-player/scripts/server_maintenance.py'))

print('== 5 HTML 引用检查 ==')
print(scmd("curl -s http://127.0.0.1/ | grep -o 'app.v[0-9]*.js\\|manifest.webmanifest\\|sw.js' | sort -u"))
print('DONE')
sftp.close(); s.close()
