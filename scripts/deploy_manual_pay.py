# -*- coding: utf-8 -*-
import paramiko, sys, os, io, time
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s=paramiko.SSHClient();s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST,port=PORT,username=USER,password=PASSWORD,timeout=15)
sftp = s.open_sftp()
base = r'F:\音乐聚合器'

def scmd(c):
    _,o,_=s.exec_command(c)
    return o.read().decode(errors='replace').strip()

sftp.put(f'{base}\\app_server.py', '/opt/music-player/app.py')
print('1 app.py')

sftp.put(f'{base}\\web\\templates\\admin.html', '/opt/music-player/web/templates/admin.html')
print('2 admin.html')

sftp.put(f'{base}\\web\\templates\\index.html', '/opt/music-player/web/templates/index.html')
print('3 index.html')

sftp.put(f'{base}\\static\\js\\app_server_latest.js', '/opt/music-player/static/js/app.v8.js')
print('4 app.v8.js')

scmd('mkdir -p /opt/music-player/conf /opt/music-player/static/payment_qr')
print('5 dirs created')

scmd('systemctl restart gunicorn-music')
time.sleep(3)
r = scmd('systemctl is-active gunicorn-music')
print(f'6 gunicorn: {r}')

r = scmd('curl -s http://127.0.0.1/static/js/app.v8.js | wc -c')
print(f'7 JS bytes: {r}')

r = scmd('curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/api/payment/qrcodes')
print(f'8 QR API: {r}')

r = scmd('curl -s http://127.0.0.1/api/payment/qrcodes')
print(f'9 QR result: {r[:120]}')

r = scmd('curl -s http://127.0.0.1/ | python3 -c "import sys;c=sys.stdin.buffer.read().decode(\'utf-8\',errors=\'replace\');i=c.find(\'app.v\');print(c[i:i+25] if i>=0 else \'not found\')"')
print(f'10 HTML ref: {r}')

sftp.close();s.close()
print('DONE')
