@echo off
setlocal

title TRAXIS System Launcher - BEL Final Year Project
color 0B

echo ========================================================================
echo   TRAXIS: City-Wide AI Engine for Multi-Camera ANPR Trajectory Tracking
echo                       Urban Traffic Analytics
echo       Bharat Electronics Limited (BEL) Project Working Prototype
echo ========================================================================
echo.

:: 1. Check Python Installation
echo [*] Checking Python environment...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    color 0C
    echo [ERROR] Python is not installed or not in system PATH.
    echo Please install Python 3.10 or higher from https://www.python.org/downloads/
    echo Make sure to check Add Python to PATH during installation.
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo     Found: %%v

:: 2. Check Node.js and NPM Installation
echo [*] Checking Node.js environment...
node --version >nul 2>&1
if %errorlevel% neq 0 (
    color 0C
    echo [ERROR] Node.js is not installed or not in system PATH.
    echo Please install Node.js LTS version from https://nodejs.org/
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('node --version 2^>^&1') do echo     Found Node: %%v
for /f "tokens=*" %%v in ('npm --version 2^>^&1') do echo     Found NPM: %%v
echo.

:: 3. Setup / Check Backend Dependencies
echo [*] Checking backend Python dependencies...
python -c "import fastapi, uvicorn, sqlalchemy, ultralytics, easyocr, networkx" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Installing required Python packages from backend\requirements.txt...
    python -m pip install -r backend\requirements.txt
    if %errorlevel% neq 0 (
        color 0C
        echo [ERROR] Failed to install Python dependencies.
        pause
        exit /b 1
    )
) else (
    echo [OK] All backend Python dependencies are satisfied.
)
echo.

:: 4. Setup / Check Frontend Dependencies
echo [*] Checking frontend node_modules...
if not exist "frontend\node_modules\" (
    echo [*] Installing frontend dependencies with npm install...
    pushd frontend
    call npm install
    popd
    if %errorlevel% neq 0 (
        color 0C
        echo [ERROR] Failed to install frontend dependencies.
        pause
        exit /b 1
    )
) else (
    echo [OK] Frontend dependencies verified.
)
echo.

:: 5. Initialize & Seed Database if needed
if not exist "data\traxis.db" (
    echo [*] Initializing TRAXIS database and seeding Karur 4-Camera Road Network...
    python scripts\seed_database.py
    echo [OK] Database seeded successfully.
) else (
    echo [OK] Database data\traxis.db found.
)
echo.

:: 6. Launch Backend Server in dedicated window
echo [*] Starting TRAXIS Central AI Backend Server on Port 8000...
start "TRAXIS Backend API Server" cmd /k "color 0A && title TRAXIS Backend Server - Port 8000 && python backend\run.py"

:: Wait 3 seconds for backend initialization
python -c "import time; time.sleep(3)"

:: 7. Launch Frontend Dev Server in dedicated window
echo [*] Starting TRAXIS GIS Command Center Frontend on Port 5173...
start "TRAXIS Frontend UI Server" cmd /k "color 09 && title TRAXIS Frontend UI - Port 5173 && cd /d %~dp0frontend && npm run dev"

:: Wait 3 seconds for frontend initialization
python -c "import time; time.sleep(3)"

:: 8. Launch Browser
echo [*] Launching GIS Command Center in your default browser...
start http://localhost:5173

echo.
echo ========================================================================
echo   TRAXIS PLATFORM IS RUNNING SUCCESSFULLY!
echo ========================================================================
echo.
echo   [*] GIS Command Center UI : http://localhost:5173
echo   [*] Central API Server    : http://localhost:8000
echo   [*] Interactive API Docs  : http://localhost:8000/docs
echo   [*] Live Detections WS    : ws://localhost:8000/ws/detections
echo   [*] Live Alerts WS        : ws://localhost:8000/ws/alerts
echo.
echo   To test the official BEL 4-Camera Trajectory Sequence:
echo   1. Open the UI at http://localhost:5173
echo   2. Click the blue 'BEL Demo (A - B - D)' button in the header.
echo   3. Inspect the trajectory, road graph, and real-time alerts.
echo.
echo   [Tip] Keep the backend and frontend terminal windows open.
echo   You can safely close this launcher window.
echo ========================================================================
pause
