@echo off
setlocal enabledelayedexpansion
title ClipForge AI - Setup

cd /d "%~dp0"

echo ========================================================
echo   ClipForge AI - One-Time Windows Setup
echo ========================================================
echo.

REM Refresh PATH for current session
for /f "tokens=2*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do set "SYS_PATH=%%b"
for /f "tokens=2*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USR_PATH=%%b"
set "PATH=%SYS_PATH%;%USR_PATH%;%PATH%"

REM Find Python 3.12 (preferred) or Python 3.10+
set "PY_CMD="
where py >nul 2>nul && (
    py -3.12 --version >nul 2>nul && set "PY_CMD=py -3.12"
)
if "%PY_CMD%"=="" (
    where python >nul 2>nul && set "PY_CMD=python"
)
if "%PY_CMD%"=="" (
    echo [ERROR] Python 3.10+ was not found. Please install Python 3.12:
    echo   winget install Python.Python.3.12
    pause
    exit /b 1
)
echo [OK] Using Python: %PY_CMD%
%PY_CMD% --version

REM Check Node.js
where node >nul 2>nul || (
    echo [ERROR] Node.js was not found. Please install Node.js LTS:
    echo   winget install OpenJS.NodeJS.LTS
    pause
    exit /b 1
)
echo [OK] Node.js:
node --version

REM Check FFmpeg
where ffmpeg >nul 2>nul && (
    echo [OK] FFmpeg found on PATH.
) || (
    echo [WARN] FFmpeg not found on PATH. Backend will check WinGet packages or imageio-ffmpeg fallback.
    echo        Recommended: winget install Gyan.FFmpeg
)

echo.
echo [1/4] Creating Python virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    %PY_CMD% -m venv .venv
)

echo [2/4] Installing Python backend dependencies...
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed installing Python packages.
    pause
    exit /b 1
)

echo [3/4] Installing and building React frontend...
pushd frontend
call npm install
if errorlevel 1 (
    popd
    echo [ERROR] npm install failed.
    pause
    exit /b 1
)
call npm run build
if errorlevel 1 (
    popd
    echo [ERROR] Frontend build failed.
    pause
    exit /b 1
)
popd

echo [4/4] Checking .env configuration...
if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    echo [INFO] Created .env from .env.example. Add your GEMINI_API_KEY in .env or inside Settings.
)

echo.
echo ========================================================
echo   Setup Complete! Double-click start.bat to launch.
echo ========================================================
pause
