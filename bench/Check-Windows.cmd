@echo off
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0Check-Windows.ps1"
if errorlevel 1 echo See Guide.txt for help. Leave your security settings unchanged.
pause
