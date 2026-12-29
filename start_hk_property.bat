@echo off
chcp 65001 >nul
title HK Property Pulse Launcher

:: Auto-detect project root (works from Desktop or project folder)
if exist "%~dp0backend\app\main.py" (
    set "ROOT=%~dp0"
) else (
    set "ROOT=C:\Users\Cooly\.gemini\antigravity\scratch\hk-property-pulse\"
)

:: Reload latest User PATH from Registry so npm is always recognized
for /f "tokens=2*" %%A in ('reg query "HKCU\Environment" /v Path 2^>nul') do set "USER_PATH=%%B"
if defined USER_PATH call set "PATH=%USER_PATH%;%PATH%"

echo ========================================================
echo   Starting HK Property Pulse...
echo   Project Root: %ROOT%
echo ========================================================

:: 1. Start Backend (FastAPI on port 8000)
start "HK Property Pulse - Backend (8000)" cmd /k "cd /d "%ROOT%backend" && "%ROOT%backend\.venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8000 --reload"

:: Wait 2 seconds for SQLite WAL and API initialization
timeout /t 2 /nobreak >nul

:: 2. Start Frontend (Next.js on port 3000)
start "HK Property Pulse - Frontend (3000)" cmd /k "cd /d "%ROOT%frontend" && npm run dev"

:: Wait 3 seconds and open dashboard in default browser
timeout /t 3 /nobreak >nul
start "" "http://localhost:3000"

exit
