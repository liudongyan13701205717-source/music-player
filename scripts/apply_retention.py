# -*- coding: utf-8 -*-
"""部署清理后的脚本与维护配置，并立即跑一次维护验证备份轮换"""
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

print('== 备份前 ==')
print(scmd('ls -la /opt/music-player/data/backups/'))
print('== 上传新维护脚本(保留3份) ==')
sftp.put(f'{base}\\scripts\\server_maintenance.py', '/opt/music-player/scripts/server_maintenance.py')
print('== 立即执行 ==')
print(scmd('python3 /opt/music-player/scripts/server_maintenance.py'))
print('== 备份后（应只剩最近3份） ==')
print(scmd('ls -la /opt/music-player/data/backups/'))
sftp.close(); s.close()
print('DONE')
