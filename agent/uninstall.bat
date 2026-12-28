@echo off
net session >nul 2>&1 || (powershell -Command "Start-Process -Verb RunAs -FilePath '%~f0'" & exit /b)
powershell -NoProfile -Command "Stop-ScheduledTask -TaskName MiddlewareHandler -ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskName MiddlewareHandler -Confirm:$false; Remove-Item \"$env:ProgramData\MiddlewareHandler\",\"$env:PUBLIC\Desktop\MiddlewareHandler.url\" -Recurse -Force"
pause
