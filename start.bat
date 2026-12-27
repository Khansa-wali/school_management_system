@echo off
cd /d "%~dp0"
if not exist .venv\ready.txt (
    py -m venv --clear .venv
    .venv\Scripts\python -m pip install -r requirements.txt || (pause & exit /b)
    echo ok> .venv\ready.txt
)
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:5000"
.venv\Scripts\python app.py
pause