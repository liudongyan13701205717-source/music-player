# -*- coding: utf-8 -*-
"""防火墙：ufw 只允许 SSH(30141)，其余入站关闭（站点走cloudflared隧道出站，无需开放80/443）"""
import paramiko, sys
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

print('== 当前状态 ==')
print(scmd('ufw status verbose 2>&1 | head -15'))
print(scmd('ss -tlnp | grep -E ":(80|443|5050|30141) " || echo "no listeners on standard ports"'))
print('== 开放SSH端口(30141) ==')
print(scmd('ufw allow 30141/tcp comment "SSH" 2>&1'))
print('== 启用防火墙 ==')
print(scmd('ufw --force enable 2>&1'))
print('== 最终状态 ==')
print(scmd('ufw status verbose 2>&1 | head -15'))
s.close()
print('DONE')
