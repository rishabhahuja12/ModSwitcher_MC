@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\restart.ps1"
if errorlevel 1 (
    pause
    exit /b 1
)
exit /b 0
