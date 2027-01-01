@echo off
setlocal
title ClipForge AI Server

cd /d "%~dp0"

REM Ensure FFmpeg, Node.js, and Python paths are available
for /f "tokens=2*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "SYS_PATH=%%b"
for /f "tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USR_PATH=%%b"
set "PATH=%SYS_PATH%;%USR_PATH%;%PATH%"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment not found. Running setup.bat first...
    call setup.bat
    if errorlevel 1 exit /b 1
)

if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
)

if not exist "frontend\dist\index.html" (
    echo [INFO] Building frontend production bundle...
    pushd frontend
    call npm run build
    popd
)

echo ========================================================
echo   ClipForge AI is starting on http://127.0.0.1:8000
echo   Keep this window open while using the website.
echo   Press Ctrl+C to stop the server.
echo ========================================================
echo.

REM Open browser after short delay
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8000"

.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pause
