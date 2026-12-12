@echo off
chcp 65001 >nul
title 灵谱本地版
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set LP_AUTO_LOGIN=1

echo ========================================
echo   灵谱本地版 - 启动中
echo ========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 没找到 Python，请先安装 Python 3.10+
    pause
    exit /b 1
)

echo 正在启动服务，请稍候...
echo 启动后浏览器会自动打开 http://127.0.0.1:8849
echo.

start "" /min cmd /c "timeout /t 4 >nul && start http://127.0.0.1:8849"

python -X utf8 -m uvicorn server.bridge:app --host 127.0.0.1 --port 8849 --log-level warning

echo.
echo 服务已停止。
pause
