@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Project virtual environment not found. See README.md for setup.
    pause
    exit /b 1
)

powershell -NoProfile -Command "try { $s = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/status' -TimeoutSec 2; if ($s.usb -and $s.game) { exit 0 }; exit 1 } catch { exit 1 }" >nul 2>&1
if not errorlevel 1 (
    start "" "http://127.0.0.1:8765"
    exit /b 0
)

powershell -NoProfile -WindowStyle Hidden -Command "Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile -Command Start-Sleep -Seconds 2; Start-Process http://127.0.0.1:8765'" >nul 2>&1
".venv\Scripts\python.exe" -u "bd2_web.py"
echo Web server stopped.
pause
