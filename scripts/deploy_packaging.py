# -*- coding: utf-8 -*-
"""部署：播放排行→我的音乐 改造 + capabilities + paths（服务器版行为不变）"""
import paramiko, sys, time
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, r'D:\音乐聚合器\scripts')
from deploy_config import HOST, PORT, USER, PASSWORD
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
sftp.put(f'{base}\\core\\paths.py', '/opt/music-player/core/paths.py')
for f in ('__init__.py', 'main.py', 'search.py', 'admin.py', 'downloads.py', 'common.py'):
    sftp.put(f'{base}\\routes\\{f}', f'/opt/music-player/routes/{f}')
sftp.put(f'{base}\\static\\js\\app.v8.js', '/opt/music-player/static/js/app.v8.js')
sftp.put(f'{base}\\web\\templates\\download.html', '/opt/music-player/web/templates/download.html')
sftp.put(f'{base}\\web\\templates\\index.html', '/opt/music-player/web/templates/index.html')
print('  OK 11 files')
print('  语法: ' + scmd('python3 -m py_compile /opt/music-player/app.py /opt/music-player/core/*.py /opt/music-player/routes/*.py && echo COMPILE_OK'))

print('== 2 重启 ==')
print('  ' + scmd('systemctl restart gunicorn-music && echo RESTART_OK'))
time.sleep(5)
print(f"  gunicorn: {scmd('systemctl is-active gunicorn-music')}")

print('== 3 验证 ==')
print('  首页: ' + scmd('curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/'))
print('  my/music: ' + scmd('curl -s http://127.0.0.1/api/my/music | head -c 60'))
print('  top-charts(应404): ' + scmd('curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/api/top-charts'))
print('  capabilities: ' + scmd('curl -s http://127.0.0.1/api/capabilities'))
print('  download页: ' + scmd('curl -s http://127.0.0.1/download | grep -c "官方客户端"'))
print('  首页我的音乐入口: ' + scmd('curl -s http://127.0.0.1/ | grep -c "我的音乐"'))
print('  匿名搜索: ' + scmd('curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1/api/search?q=test&limit=2"'))
sftp.close(); s.close()
print('DONE')
