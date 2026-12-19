@echo off
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0Compare.ps1"
if errorlevel 1 echo The check could not complete. See Guide.txt. Leave your security settings unchanged.
pause
