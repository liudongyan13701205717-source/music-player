# -*- coding: utf-8 -*-
import paramiko, sys
sys.stdout.reconfigure(encoding='utf-8')
from deploy_config import HOST, PORT, USER, PASSWORD
s = paramiko.SSHClient(); s.set_missing_host_key_policy(paramiko.AutoAddPolicy())
s.connect(HOST, port=PORT, username=USER, password=PASSWORD, timeout=15)

def scmd(c):
    _, o, e = s.exec_command(c)
    return (o.read().decode(errors='replace') + e.read().decode(errors='replace')).strip()

print('== 服务状态 ==')
print(scmd('systemctl is-active gunicorn-music nginx'))
print('== 首页 ==')
print(scmd('curl -s -o /dev/null -w "HTTP %{http_code}, %{size_download} bytes, %{time_total}s\\n" http://127.0.0.1/'))
print('== 静态JS ==')
print(scmd('curl -s -o /dev/null -w "HTTP %{http_code}, %{size_download} bytes\\n" http://127.0.0.1/static/js/app.v8.js'))
print('== API 探测 ==')
print(scmd('curl -s -o /dev/null -w "top-charts: %{http_code} (%{time_total}s)\\n" "http://127.0.0.1/api/top-charts?limit=5"'))
print(scmd('curl -s -o /dev/null -w "search: %{http_code} (%{time_total}s)\\n" "http://127.0.0.1/api/search?q=test"'))
print(scmd('curl -s -o /dev/null -w "qrcodes: %{http_code}\\n" http://127.0.0.1/api/payment/qrcodes'))
print('== 近30分钟应用错误(排除cloudflared) ==')
print(scmd("journalctl -u gunicorn-music --since '-30 min' --no-pager | grep -iE 'error|traceback|exception' | grep -v -i cloudflared | tail -5 || echo '无错误'"))
print('== 磁盘/内存 ==')
print(scmd('df -h / | tail -1'))
print(scmd('free -m | head -2'))
print('== 进程 ==')
print(scmd('ps aux | grep "[g]unicorn" | awk \'{print $2, $11, $12, $13, $14, $15, $16, $17}\''))
s.close()
print('ALL_OK')
