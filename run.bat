@echo off
:: Force script to run inside the folder where run.bat is located
cd /d "%~dp0"

title Starting Flask Server and Tunnel

echo Starting Flask server (the project data is reset on every start)...
:: Reset to the clean project data every time the program starts on this computer
set RESET_ON_START=1
:: Launch Flask in its own window so errors stay visible
if exist "venv\Scripts\python.exe" (
  start "Flask Server" cmd /k "venv\Scripts\python.exe app.py"
) else (
  start "Flask Server" cmd /k "python app.py"
)

:: Give Flask 3 seconds to boot up before opening the tunnel
timeout /t 3 /nobreak >nul

echo Launching Cloudflare Tunnel...
:: Launch Cloudflare Tunnel in its own window (change 5000 to 8080 if using Waitress)
start "Cloudflare Tunnel" cmd /k "cloudflared.exe tunnel --url http://localhost:5000"

echo.
echo Server and Tunnel launched! Keep both windows open.
pause