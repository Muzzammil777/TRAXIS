@echo off
setlocal

if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Backend Python environment is missing. Follow the one-time setup in README.md.
    exit /b 1
)
if not exist "%~dp0backend\.env" (
    echo backend\.env is missing. Follow the Supabase setup in README.md.
    exit /b 1
)
where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo npm.cmd is missing. Install Node.js as described in README.md.
    exit /b 1
)
if not exist "%~dp0frontend\node_modules\.bin\vite.cmd" (
    echo Frontend dependencies are missing. Run npm.cmd --prefix frontend ci from the project folder.
    exit /b 1
)

start "TRAXIS API" /D "%~dp0backend" "%ComSpec%" /k ..\.venv\Scripts\python.exe -m uvicorn traxis.api:app --host 127.0.0.1 --port 8000
start "TRAXIS Frontend" /D "%~dp0frontend" "%ComSpec%" /k npm.cmd run dev -- --host 127.0.0.1 --port 5173
if exist "%~dp0.venv-models\Scripts\python.exe" (
    start "TRAXIS Camera Worker" /D "%~dp0." "%ComSpec%" /k .venv-models\Scripts\python.exe -u laptop/camera_worker.py --api http://127.0.0.1:8000 --wait-for-api 60
) else (
    echo Camera worker skipped. Set up .venv-models and the laptop models using README.md.
)
echo Open http://127.0.0.1:5173/ when Vite is ready. Stop each service with Ctrl+C in its window.
