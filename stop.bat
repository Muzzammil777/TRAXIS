@echo off
title Stop TRAXIS System
color 0C

echo ========================================================================
echo   Stopping TRAXIS Backend and Frontend Servers...
echo ========================================================================
echo.

echo [*] Terminating processes on Port 8000 (Backend API)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8000') do (
    taskkill /F /PID %%a >nul 2>&1
)

echo [*] Terminating processes on Port 5173 (Frontend UI)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :5173') do (
    taskkill /F /PID %%a >nul 2>&1
)

echo.
echo [OK] All TRAXIS server processes stopped successfully.
timeout /t 2 >nul
exit /b 0
