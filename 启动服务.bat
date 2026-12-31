@echo off
chcp 936 >nul
title 音乐聚合播放器服务
set "SYS32=%SystemRoot%\System32"

echo [1/4] 正在检查更新(网络不通会自动跳过,最多约5秒)...
cd /d "%~dp0"
python scripts\self_update.py

echo.
echo [2/4] 正在关闭旧服务...
for /f "tokens=5" %%p in ('%SYS32%\netstat.exe -ano ^| %SYS32%\findstr.exe ":5050" ^| %SYS32%\findstr.exe "LISTENING"') do %SYS32%\taskkill.exe /f /pid %%p >nul 2>&1

echo [3/4] 正在启动服务...
cd /d "%~dp0"
set PORT=5050
start "音乐播放器" /min python app.py

%SYS32%\ping.exe -n 5 127.0.0.1 >nul

echo [4/4] 正在打开浏览器...
start http://localhost:5050

echo ========================================
echo   服务已启动
echo   本地地址: http://localhost:5050
echo   关闭窗口即停止服务
echo ========================================
echo.
pause
