# -*- coding: utf-8 -*-
import paramiko, sys
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

print('== 全端口监听 ==')
print(scmd('ss -tlnp'))
print('== sshd 配置 ==')
print(scmd('grep -E "^Port|^ListenAddress" /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf 2>/dev/null'))
print('== nginx 是否监听30141 ==')
print(scmd('nginx -T 2>/dev/null | grep -B2 -A4 "listen 30141" || echo "nginx无30141监听"'))
s.close()
print('DONE')
