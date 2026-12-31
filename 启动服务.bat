@echo off
chcp 936 >nul
title 音乐聚合播放器
set "SYS32=%SystemRoot%\System32"
cd /d "%~dp0"

echo [1/4] 正在检查更新(网络不通会自动跳过,最多约5秒)...
python scripts\self_update.py --quiet

echo [2/4] 正在关闭旧服务...
for /f "tokens=5" %%p in ('%SYS32%\netstat.exe -ano ^| %SYS32%\findstr.exe ":5050" ^| %SYS32%\findstr.exe "LISTENING"') do %SYS32%\taskkill.exe /f /pid %%p >nul 2>&1

echo [3/4] 正在启动服务(后台运行,无窗口)...
set PORT=5050
set "PYW=pythonw"
where pythonw >nul 2>&1 || set "PYW=python"
start "" "%PYW%" app.py

%SYS32%\ping.exe -n 4 127.0.0.1 >nul

echo [4/4] 正在打开浏览器...
start http://localhost:5050

echo ========================================
echo   服务已在后台启动(没有黑色窗口)
echo   本地地址: http://localhost:5050
echo   要停止: 再双击本文件会自动重启服务;
echo           或在任务管理器结束 pythonw.exe
echo ========================================
echo.
%SYS32%\ping.exe -n 3 127.0.0.1 >nul
