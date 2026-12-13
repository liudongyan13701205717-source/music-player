# -*- coding: utf-8 -*-
import paramiko, sys, json
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

print('== 预热日志 ==')
print(scmd('journalctl -u gunicorn-music --since "15 min ago" --no-pager | grep -i prewarm | tail -3'))

print('== 真实B站封面测试 ==')
cover = scmd("curl -s 'https://api.bilibili.com/x/web-interface/search/type?search_type=video&keyword=%E6%B5%B7%E9%98%94%E7%A9%BA%E7%9B%B4' | python3 -c \"import sys,json;d=json.load(sys.stdin);r=[x for x in d.get('data',{}).get('result',[]) if x.get('pic')];print(r[0]['pic'] if r else '')\"")
print(f'  封面URL: {cover[:80]}')
if cover.startswith('http'):
    print(scmd('curl -s -D - -o /dev/null "http://127.0.0.1/api/image/proxy?url=' + cover + '" | grep -iE "^HTTP|cache-control"'))
    print('  再请求一次(命中磁盘缓存):')
    print(scmd('curl -s -D - -o /dev/null "http://127.0.0.1/api/image/proxy?url=' + cover + '" | grep -iE "^HTTP|cache-control"'))

print('== 清理测试用户 ==')
print(scmd("python3 -c \"import sqlite3;c=sqlite3.connect('/opt/music-player/data/favorites.db');c.execute(\\\"DELETE FROM users WHERE email='test_opt@example.com'\\\");c.execute(\\\"DELETE FROM sessions WHERE user_id=71\\\");c.commit();print('deleted test user')\""))
s.close()
print('DONE')
