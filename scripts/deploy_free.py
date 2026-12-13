# -*- coding: utf-8 -*-
"""部署免费版：去VIP代码上线 + 管理密码轮换到 systemd 环境变量 + 冒烟验证"""
import paramiko, sys, time, json
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, r'D:\音乐聚合器\scripts')
from deploy_config import HOST, PORT, USER, PASSWORD

# 新管理密码（本地 conf/ 下，不入库）
pw_line, new_hash = open(r'D:\音乐聚合器\conf\admin_password.txt').read().strip().splitlines()[:2]

s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)
sftp = s.open_sftp()
base = r'D:\音乐聚合器'

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

print('== 1 上传 ==')
sftp.put(f'{base}\\app.py', '/opt/music-player/app.py')
sftp.put(f'{base}\\core\\database.py', '/opt/music-player/core/database.py')
sftp.put(f'{base}\\core\\helpers.py', '/opt/music-player/core/helpers.py')
for f in ('__init__.py', 'common.py', 'main.py', 'auth.py', 'search.py', 'player.py', 'favorites.py', 'admin.py', 'downloads.py'):
    sftp.put(f'{base}\\routes\\{f}', f'/opt/music-player/routes/{f}')
sftp.put(f'{base}\\web\\templates\\index.html', '/opt/music-player/web/templates/index.html')
sftp.put(f'{base}\\web\\templates\\admin.html', '/opt/music-player/web/templates/admin.html')
sftp.put(f'{base}\\static\\js\\app_server_latest.js', '/opt/music-player/static/js/app.v8.js')
sftp.put(f'{base}\\README.md', '/opt/music-player/README.md')
print('  OK 14 files')

print('== 2 删除废弃模块 ==')
print('  ' + scmd('rm -f /opt/music-player/routes/vip_pay.py /opt/music-player/core/wechat_pay.py && echo REMOVED'))
print('  语法: ' + scmd('python3 -m py_compile /opt/music-player/app.py /opt/music-player/routes/*.py /opt/music-player/core/*.py && echo COMPILE_OK'))

print('== 3 管理密码轮换到 systemd drop-in ==')
dropin_cmd = (
    "mkdir -p /etc/systemd/system/gunicorn-music.service.d && "
    "printf '[Service]\\nEnvironment=MUSIC_ADMIN_PASSWORD_HASH=%s\\n' '%s' > /etc/systemd/system/gunicorn-music.service.d/admin-hash.conf && "
    "systemctl daemon-reload && echo DROPIN_OK"
) % (new_hash, new_hash)
print('  ' + scmd(dropin_cmd))

print('== 4 重启 ==')
print('  ' + scmd('systemctl restart gunicorn-music && echo RESTART_OK'))
time.sleep(5)
print(f'  gunicorn: {scmd("systemctl is-active gunicorn-music")}')

print('== 5 冒烟 ==')
print('  ' + scmd('curl -s -o /dev/null -w "首页: %{http_code}" http://127.0.0.1/'))
print('  ' + scmd('curl -s -o /dev/null -w "vip/status: %{http_code}" http://127.0.0.1/api/vip/status'))
print('  ' + scmd('curl -s -o /dev/null -w "收藏匿名: %{http_code}" http://127.0.0.1/api/favorites'))
print('  ' + scmd('curl -s -o /dev/null -w "下载匿名: %{http_code}" "http://127.0.0.1/api/download?platform=bilibili&song_id=BV1x"'))
print('  ' + scmd('curl -s -o /dev/null -w "grant-vip(应404): %{http_code}" -X POST http://127.0.0.1/api/admin/grant-vip'))
sr = scmd('curl -s "http://127.0.0.1/api/search?q=test&limit=3"')
print('  匿名搜索: ' + ('OK ' + sr[:60] if '"results"' in sr else 'FAIL ' + sr[:100]))

print('== 6 新密码登录 / 旧密码作废 ==')
r_new = scmd("curl -s -X POST http://127.0.0.1/api/admin/auth -H 'Content-Type: application/json' -d '%s'" % json.dumps({"password": pw_line}))
try:
    tok = json.loads(r_new).get('token', '')
    print('  新密码登录: ' + ('OK' if tok else 'FAIL ' + r_new[:80]))
    if tok:
        print('  search-health: ' + scmd("curl -s -o /dev/null -w '%%{http_code}' http://127.0.0.1/api/admin/search-health -H 'X-Admin-Token: %s'" % tok))
        print('  users: ' + scmd("curl -s -o /dev/null -w '%%{http_code}' http://127.0.0.1/api/admin/users -H 'X-Admin-Token: %s'" % tok))
except Exception as e:
    print('  新密码登录解析失败:', e, r_new[:100])
r_old = scmd("curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1/api/admin/auth -H 'Content-Type: application/json' -d '{\"password\":\"admin123\"}'")
print(f'  弱密码尝试(应401): {r_old}')

print('DONE')
sftp.close(); s.close()
