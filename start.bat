@echo off
rem One command to run Job Radar: stops any copy already running, starts the
rem web app (Python API + Next.js page in web\) with the latest code and opens it in the browser.
rem Scan and match happen from the web page. While it is open it also
rem scans and emails new openings every 2 hours (auto_email in config.yaml).
rem Ctrl+C stops it.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop.ps1"
if errorlevel 1 (
  echo Keeping the running scan - opening the page.
  start http://127.0.0.1:3000
  exit /b 0
)
start "" cmd /c "timeout /t 8 /nobreak >nul & start http://127.0.0.1:3000"
"C:\Program Files\Git\bin\bash.exe" ./run-web.sh
