@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo ==========================================
echo    灵谱自由版 Lingpu-Free
echo    本地 AI 音乐工作台
echo ==========================================
echo.

rem ---------- 找 Python ----------
set "PY="
for %%P in (python.exe) do if not defined PY set "PY=%%~$PATH:P"
if not defined PY (
    for %%V in (312 313 311 310) do (
        if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" (
            if not defined PY set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
        )
    )
)
if not defined PY (
    echo [错误] 没找到 Python。
    echo 请先安装 Python 3.10 或更高版本： https://www.python.org/downloads/
    echo 安装时记得勾选 "Add Python to PATH"
    echo.
    pause
    exit /b 1
)
echo [1/4] Python: %PY%
"%PY%" --version

rem ---------- 装依赖 ----------
echo.
echo [2/4] 检查依赖...
"%PY%" -c "import fastapi,uvicorn,mido,librosa,music21" >nul 2>&1
if errorlevel 1 (
    echo       首次运行，正在安装依赖（大约 3-5 分钟）...
    "%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络后重试。
        pause
        exit /b 1
    )
) else (
    echo       依赖已就绪
)

rem ---------- 模型 ----------
echo.
echo [3/4] 检查乐谱识别模型（首次约 157MB）...
"%PY%" -c "from server.engines import omr_available; ok,msg=omr_available(); exit(0 if ok else 1)" >nul 2>&1
if errorlevel 1 (
    echo       模型未就绪，正在下载...
    "%PY%" -m server.setup_models
    if errorlevel 1 (
        echo [警告] 模型下载失败。乐谱识别将不可用，其他功能正常。
        echo        可以稍后手动运行： python -m server.setup_models
    )
) else (
    echo       模型已就绪
)

rem ---------- 前端 ----------
echo.
echo [4/4] 检查前端...
if not exist "web\dist\index.html" (
    echo       正在构建前端（首次需要 1-2 分钟）...
    pushd web
    where npm >nul 2>&1
    if errorlevel 1 (
        echo [错误] 没找到 npm，请先安装 Node.js： https://nodejs.org/
        popd
        pause
        exit /b 1
    )
    call npm install --silent
    call npm run build
    popd
    if not exist "web\dist\index.html" (
        echo [错误] 前端构建失败
        pause
        exit /b 1
    )
) else (
    echo       前端已就绪
)

rem ---------- 启动 ----------
echo.
echo ==========================================
echo   启动中...
echo   浏览器打开: http://127.0.0.1:8848
echo   关闭这个窗口即可停止服务
echo ==========================================
echo.

start "" http://127.0.0.1:8848

"%PY%" -m uvicorn server.app:app --host 127.0.0.1 --port 8848

pause
