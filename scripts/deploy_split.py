# -*- coding: utf-8 -*-
"""部署代码拆分：app.py 工厂 + routes/ 包 + core/helpers.py + env可配置 + 日志落盘"""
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
sftp.put(f'{base}\\app.py', '/opt/music-player/app.py')
sftp.put(f'{base}\\core\\database.py', '/opt/music-player/core/database.py')
sftp.put(f'{base}\\core\\helpers.py', '/opt/music-player/core/helpers.py')
scmd('mkdir -p /opt/music-player/routes')
for f in ('__init__.py', 'common.py', 'main.py', 'auth.py', 'search.py', 'player.py', 'favorites.py', 'vip_pay.py', 'admin.py', 'downloads.py'):
    sftp.put(f'{base}\\routes\\{f}', f'/opt/music-player/routes/{f}')
print('  OK 13 files')

print('== 2 语法检查 ==')
print(scmd('python3 -m py_compile /opt/music-player/app.py /opt/music-player/routes/*.py /opt/music-player/core/helpers.py && echo COMPILE_OK'))

print('== 3 重启 ==')
print(scmd('systemctl restart gunicorn-music && echo RESTART_OK'))
time.sleep(5)
print(f"  gunicorn: {scmd('systemctl is-active gunicorn-music')}")

print('== 4 验证 ==')
print(scmd('curl -s -o /dev/null -w "首页: %{http_code}\\n" http://127.0.0.1/'))
print(scmd('curl -s -o /dev/null -w "search-health 未登录: %{http_code}\\n" http://127.0.0.1/api/admin/search-health'))
print(scmd('curl -s -o /dev/null -w "vip/status 未登录: %{http_code}\\n" http://127.0.0.1/api/vip/status'))
print(scmd('curl -s -o /dev/null -w "stream/paojiao: %{http_code}\\n" http://127.0.0.1/api/stream/paojiao'))
print(scmd('curl -s -o /dev/null -w "image/proxy 无参: %{http_code}\\n" "http://127.0.0.1/api/image/proxy"'))
print(scmd('curl -s -o /dev/null -w "downloads 公开: %{http_code}\\n" http://127.0.0.1/api/downloads'))
print(scmd('curl -s -o /dev/null -w "m3u 未登录: %{http_code}\\n" http://127.0.0.1/api/export/m3u'))
print(scmd('curl -s -o /dev/null -w "播放器状态: %{http_code}\\n" http://127.0.0.1/api/player/state'))
print(scmd('curl -s -o /dev/null -w "bilibili流未登录: %{http_code}\\n" "http://127.0.0.1/api/stream/bilibili?bvid=BV1"'))
print(scmd('curl -s -o /dev/null -w "search 未登录: %{http_code}\\n" "http://127.0.0.1/api/search?q=test"'))

print('== 5 日志落盘 ==')
print(scmd('ls -la /opt/music-player/logs/ 2>/dev/null || echo "logs目录未创建"'))
print(scmd('grep -c "gunicorn" /opt/music-player/logs/app.log 2>/dev/null || echo "日志文件暂无内容"'))
print(scmd('journalctl -u gunicorn-music --since 1 min --no-pager | grep -i -E "error|traceback" | head -5 || echo "无错误日志"'))
print(scmd('journalctl -u gunicorn-music --since 2 min --no-pager | grep -i prewarm | tail -2 || echo 预热日志未出现'))

print('== 6 注册/收藏链路冒烟 ==')
email = f"smoke_{int(time.time())}@example.com"
reg = scmd(f"curl -s -X POST http://127.0.0.1/api/auth/register -H 'Content-Type: application/json' -d '{{\"email\":\"{email}\",\"password\":\"smoke123\"}}'")
print(f"  register: {reg[:120]}")
import json as _json
try:
    token = _json.loads(reg).get('token', '')
    if token:
        vip = scmd(f"curl -s http://127.0.0.1/api/vip/status -H 'Authorization: Bearer {token}'")
        print(f"  vip/status: {vip[:120]}")
        fav = scmd(f"curl -s -X POST http://127.0.0.1/api/favorites/add -H 'Content-Type: application/json' -H 'Authorization: Bearer {token}' -d '{{\"song\":{{\"id\":\"bilibili_BVsmoke001\",\"title\":\"冒烟测试\",\"artist\":\"部署验证\",\"platform\":\"bilibili\"}}}}'")
        print(f"  favorites/add: {fav[:120]}")
        m3u = scmd(f"curl -s -o /dev/null -w 'export/m3u: %{{http_code}}' http://127.0.0.1/api/export/m3u -H 'Authorization: Bearer {token}'")
        print(f"  {m3u}")
except Exception as e:
    print(f"  register解析失败: {e}")

print('DONE')
sftp.close(); s.close()
