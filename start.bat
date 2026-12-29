@echo off
cd /d "%~dp0"
start "" /b cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:8400"
.venv\Scripts\python.exe -m requisight
