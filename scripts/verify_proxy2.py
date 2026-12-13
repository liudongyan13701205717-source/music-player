# -*- coding: utf-8 -*-
import paramiko, sys, hashlib
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

img_url = 'https://i0.hdslb.com/bfs/archive/testcover.jpg'
key = hashlib.sha256(img_url.encode()).hexdigest()[:32]
print('== 注入缓存条目并测试响应头 ==')
print(scmd(f"python3 -c \"import os;open('/opt/music-player/data/image_cache/{key}','wb').write(b'\\xff\\xd8\\xff\\xe0fakejpeg')\""))
print(scmd('curl -s -D - -o /dev/null "http://127.0.0.1/api/image/proxy?url=' + img_url + '" | grep -iE "^HTTP|cache-control|content-type"'))
print('== 清理测试缓存 ==')
print(scmd(f'rm -f /opt/music-player/data/image_cache/{key} && echo cleaned'))
s.close()
print('DONE')
