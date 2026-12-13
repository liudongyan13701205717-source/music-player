# -*- coding: utf-8 -*-
"""异地备份：从服务器拉取最新数据库备份到本地 F:\音乐聚合器\backups_offsite\
建议在 Windows 任务计划程序中每日运行。"""
import paramiko, sys, os, io, glob
sys.stdout.reconfigure(encoding='utf-8')

from deploy_config import HOST, PORT, USER, PASSWORD
LOCAL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backups_offsite')
REMOTE_BACKUP_DIR = '/opt/music-player/data/backups'
KEEP_LOCAL = 30  # 本地保留最近30份

def main():
    os.makedirs(LOCAL_DIR, exist_ok=True)
    s = paramiko.SSHClient()
    s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)
    sftp = s.open_sftp()
    try:
        files = sorted(sftp.listdir(REMOTE_BACKUP_DIR))
        if not files:
            print('服务器暂无备份')
            return
        latest = files[-1]
        remote_path = f'{REMOTE_BACKUP_DIR}/{latest}'
        local_path = os.path.join(LOCAL_DIR, latest)
        if os.path.exists(local_path):
            print(f'已是最新: {latest}')
        else:
            sftp.get(remote_path, local_path)
            size = os.path.getsize(local_path)
            print(f'拉取成功: {latest} ({size} bytes) -> {local_path}')
        # 清理本地旧备份
        old = sorted(glob.glob(os.path.join(LOCAL_DIR, 'favorites_*.db')))
        while len(old) > KEEP_LOCAL:
            f = old.pop(0)
            os.remove(f)
            print(f'清理旧备份: {f}')
    finally:
        sftp.close()
        s.close()

if __name__ == '__main__':
    main()
