@echo off
setlocal
title ClipForge AI - Public HTTPS Launcher

cd /d "%~dp0"

REM Refresh PATH for current session (FFmpeg, Node.js, cloudflared, Python)
for /f "tokens=2*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "SYS_PATH=%%b"
for /f "tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USR_PATH=%%b"
set "PATH=%SYS_PATH%;%USR_PATH%;%PATH%"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment not found. Running setup.bat first...
    call setup.bat
    if errorlevel 1 exit /b 1
)

if not exist "frontend\dist\index.html" (
    echo [INFO] Building frontend production bundle...
    pushd frontend
    call npm run build
    popd
)

where cloudflared >nul 2>nul
if errorlevel 1 (
    echo [ERROR] cloudflared not found. Install it with:
    echo   winget install --id Cloudflare.cloudflared -e
    pause
    exit /b 1
)

echo ========================================================
echo   Starting ClipForge AI + Free Cloudflare HTTPS Tunnel
echo ========================================================
echo.
echo [1/2] Starting local backend if not already running...
powershell -NoProfile -Command "try { Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    start "ClipForge AI Backend" cmd /c "cd /d \"%~dp0\" && .venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"
    timeout /t 4 /nobreak >nul
)

echo [2/2] Opening public HTTPS tunnel...
echo.
echo   Look for the line containing:  https://xxxx.trycloudflare.com
echo   Share or open that link from ANY device (PC or phone)!
echo   Keep this window open while using the public link.
echo   Press Ctrl+C to stop the tunnel.
echo ========================================================
echo.

cloudflared tunnel --url http://127.0.0.1:8000
pause
