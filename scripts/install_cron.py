# -*- coding: utf-8 -*-
import paramiko, sys
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)
sftp = s.open_sftp()

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

existing = scmd('crontab -l 2>/dev/null')
line = '30 3 * * * /usr/bin/python3 /opt/music-player/scripts/server_maintenance.py >> /opt/music-player/logs/maintenance.log 2>&1'
if 'server_maintenance' not in existing:
    combined = (existing + '\n' + line + '\n') if existing else (line + '\n')
    with sftp.open('/tmp/cron_new.txt', 'w') as f:
        f.write(combined)
    print(scmd('crontab /tmp/cron_new.txt && echo INSTALL_OK'))
    print(scmd('rm -f /tmp/cron_new.txt'))
else:
    print('already present')
print(scmd('crontab -l'))
sftp.close(); s.close()
