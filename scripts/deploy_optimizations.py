# -*- coding: utf-8 -*-
"""部署性能与安全优化：DB索引/Pragmas、nginx安全头+keepalive、gunicorn双worker、每日备份与清理cron"""
import paramiko, sys, time
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)
sftp = s.open_sftp()
base = r'F:\音乐聚合器'

def scmd(c):
    _, o, e = s.exec_command(c)
    out = o.read().decode(errors='replace').strip()
    err = e.read().decode(errors='replace').strip()
    return (out + ('\n' + err if err else '')).strip()

print('== 1 上传文件 ==')
print(scmd('mkdir -p /opt/music-player/scripts /opt/music-player/logs'))
sftp.put(f'{base}\\core\\database.py', '/opt/music-player/core/database.py')
print('  core/database.py')
sftp.put(f'{base}\\scripts\\server_maintenance.py', '/opt/music-player/scripts/server_maintenance.py')
print('  scripts/server_maintenance.py')
sftp.put(f'{base}\\nginx_music_gzip.conf', '/opt/music-player/nginx_music.conf')
print('  nginx_music.conf')

print('== 2 nginx 校验并加载 ==')
print(scmd('nginx -t'))
print(scmd('systemctl reload nginx && echo RELOAD_OK'))
print(scmd('curl -s -D - -o /dev/null http://127.0.0.1/ | head -20'))

print('== 3 gunicorn 调优 (2 workers + gthread) ==')
cur = scmd('grep ExecStart /etc/systemd/system/gunicorn-music.service')
print(f'  当前: {cur}')
new = cur.replace('--workers 1', '--workers 2').replace('--threads 8', '--threads 8 --worker-class gthread')
print(f'  目标: {new}')
print(scmd(f"sed -i 's|^ExecStart=.*|ExecStart={new.replace('ExecStart=', '')}|' /etc/systemd/system/gunicorn-music.service && echo SED_OK"))
print(scmd('systemctl daemon-reload && systemctl restart gunicorn-music && echo RESTART_OK'))
time.sleep(4)
print(f"  gunicorn: {scmd('systemctl is-active gunicorn-music')}")
print(f"  workers: {scmd('ps aux | grep -c \"[g]unicorn.*--workers\"')} 个进程")

print('== 4 每日备份与清理 cron ==')
print(scmd('mkdir -p /opt/music-player/scripts'))
cron = scmd('crontab -l 2>/dev/null')
if 'server_maintenance' not in cron:
    new_cron = cron + '\n30 3 * * * /usr/bin/python3 /opt/music-player/scripts/server_maintenance.py >> /opt/music-player/logs/maintenance.log 2>&1\n' if cron else '30 3 * * * /usr/bin/python3 /opt/music-player/scripts/server_maintenance.py >> /opt/music-player/logs/maintenance.log 2>&1\n'
    print(scmd(f'crontab - <<\'EOF\'{new_cron}EOF && echo CRON_OK'))
else:
    print('  cron 已存在，跳过')
print(scmd('crontab -l | grep server_maintenance'))

print('== 5 立即执行一次维护 ==')
print(scmd('python3 /opt/music-player/scripts/server_maintenance.py'))

print('== 6 验证 ==')
print(scmd('curl -s -D - -o /dev/null http://127.0.0.1/ | grep -iE "x-frame|x-content|referrer|permissions|keep-alive" || echo "headers missing"'))
idx_cmd = "python3 -c \"import sqlite3;c=sqlite3.connect('/opt/music-player/data/favorites.db');print([r[0] for r in c.execute(\\\"SELECT name FROM sqlite_master WHERE type='index'\\\") if 'idx_' in r[0]])\""
print(f"  索引: {scmd(idx_cmd)}")
print(f"  备份: {scmd('ls -la /opt/music-player/data/backups/ | tail -3')}")
print('DONE')
sftp.close(); s.close()
