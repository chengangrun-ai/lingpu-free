@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo ==========================================
echo    灵谱 · 原版前端 + 本地后端
echo ==========================================
echo.

set "PY="
for %%P in (python.exe) do if not defined PY set "PY=%%~$PATH:P"
if not defined PY (
    for %%V in (313 312 311 310) do (
        if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
            if not defined PY set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
        )
    )
)
if not defined PY (
    echo [错误] 没找到 Python，请先安装 https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/3] 检查依赖...
"%PY%" -c "import fastapi,uvicorn,mido,librosa,music21,opencv_python" >nul 2>&1
if errorlevel 1 (
    echo       正在安装依赖...
    "%PY%" -m pip install -q -r requirements.txt
)

echo [2/3] 检查原版前端...
if not exist "..\lingpu-original\index.html" (
    echo [错误] 找不到 ..\lingpu-original\index.html
    echo        原版前端文件不在预期位置
    pause
    exit /b 1
)
echo       原版前端就绪

echo [3/3] 启动...
echo.
echo   ==========================================
echo    请用浏览器打开:  http://127.0.0.1:8849
echo   ==========================================
echo.
echo   这是在跑了：
echo     - 原版 lingpu.cn 的完整前端（194 个原始分片，一行没改）
echo     - 本地后端（SQLite + 本地 OMR/音频/AI 引擎）
echo     - 不连 lingpu.cn，不花钱，数据全在本机
echo.

start "" http://127.0.0.1:8849

"%PY%" -m uvicorn server.bridge:app --host 127.0.0.1 --port 8849

pause
