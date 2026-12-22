@echo off
cd /d "%~dp0"
start "" /b cmd /c "timeout /t 5 /nobreak >nul & start http://127.0.0.1:8000"
.venv\Scripts\python app.py
pause
