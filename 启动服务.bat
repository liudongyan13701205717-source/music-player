@echo off
chcp 65001 >nul
title 音乐聚合播放器服务

echo [1/3] 正在关闭旧服务...
tasklist /fi "imagename eq wsl.exe" /fo csv /nh 2>nul | find /i "wsl.exe" >nul && (
    echo 发现旧服务，正在停止...
    taskkill /f /im wsl.exe >nul 2>&1
    timeout /t 2 /nobreak >nul
)

rem 项目目录：本脚本所在目录（WSL 内路径）
for %%i in ("%~dp0.") do set "WIN_DIR=%%~fi"
set WSL_DIR=%WIN_DIR:\=/%
set WSL_DIR=%WSL_DIR:C:=/mnt/c%
set WSL_DIR=%WSL_DIR:D:=/mnt/d%

echo [2/3] 正在启动服务...
start "音乐播放器" /min cmd /c "wsl.exe bash -c \"cd '%WSL_DIR%' ^&^& PORT=5050 python3 app.py\""

timeout /t 4 /nobreak >nul

echo [3/3] 正在打开浏览器...
start http://localhost:5050

echo.
echo ========================================
echo   服务已启动
echo   本地地址: http://localhost:5050
echo   关闭窗口即停止服务
echo ========================================
echo.
pause
