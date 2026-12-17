@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0laptop\start-render.ps1"
set "TRAXIS_EXIT_CODE=%ERRORLEVEL%"
if not "%TRAXIS_EXIT_CODE%"=="0" pause
exit /b %TRAXIS_EXIT_CODE%
