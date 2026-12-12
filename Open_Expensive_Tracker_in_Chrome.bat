@echo off
title Student Expense Tracker
cd /d "%~dp0"

echo Starting Student Expense Tracker...
where py >nul 2>nul
if %errorlevel%==0 (
    start "Expense Tracker Server" /min cmd /c "py app.py"
) else (
    start "Expense Tracker Server" /min cmd /c "python app.py"
)

timeout /t 3 /nobreak >nul
start "" chrome "http://127.0.0.1:5000"

echo.
echo The application is opening in Google Chrome.
echo Keep the server window running while you use the tracker.
pause