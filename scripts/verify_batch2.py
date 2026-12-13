# -*- coding: utf-8 -*-
import paramiko, sys
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

print('== 预热日志 ==')
print(scmd('journalctl -u gunicorn-music --since 15 min --no-pager | grep -i prewarm | tail -3'))
print('== 图片代理响应头 ==')
img = 'https://i0.hdslb.com/bfs/archive/4d5b41d0b2c10760bea1a35d0f4f36c1e1c5c1f1.jpg'
print(scmd('curl -s -D - -o /dev/null "http://127.0.0.1/api/image/proxy?url=' + img + '" | grep -iE "^HTTP|cache-control"'))
print('== 通知API登录流程(注册临时用户测试) ==')
print(scmd("curl -s -X POST http://127.0.0.1/api/auth/register -H 'Content-Type: application/json' -d '{\"email\":\"test_opt@example.com\",\"password\":\"test123456\"}' | head -c 200"))
print(scmd("curl -s -X POST http://127.0.0.1/api/auth/login -H 'Content-Type: application/json' -d '{\"email\":\"test_opt@example.com\",\"password\":\"test123456\"}' | head -c 200"))
s.close()
print('DONE')
