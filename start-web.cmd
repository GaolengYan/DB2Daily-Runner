@echo off
setlocal
cd /d "%~dp0"
set "PSModulePath="
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0startup.ps1" %*
set "startup_exit=%errorlevel%"
if not "%startup_exit%"=="0" pause
exit /b %startup_exit%
