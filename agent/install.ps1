$ErrorActionPreference = 'Stop'
# The service account can only use a Python installed for all users (under Program Files).
function Find-Python {
    Get-ChildItem "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue |
        Where-Object { [int]($_.Directory.Name -replace '\D') -ge 39 } |
        Sort-Object { [int]($_.Directory.Name -replace '\D') } -Descending | Select-Object -First 1
}
$python = Find-Python
if (-not $python) {
    Write-Host "Installing Python for all users..."
    winget install -e --id Python.Python.3.12 --scope machine --accept-source-agreements --accept-package-agreements
    $python = Find-Python
}
if (-not $python) { throw "Install Python from python.org with 'Install for all users' ticked, then run this again." }

$dir = "$env:ProgramData\MiddlewareHandler"
Stop-ScheduledTask -TaskName MiddlewareHandler -ErrorAction SilentlyContinue
# Upgrade from the old name (PortBridge): remove it and keep its saved settings.
$old = "$env:ProgramData\PortBridge"
Stop-ScheduledTask -TaskName PortBridge -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName PortBridge -Confirm:$false -ErrorAction SilentlyContinue
if ((Test-Path "$old\config.json") -and -not (Test-Path "$dir\config.json")) {
    New-Item -ItemType Directory -Force $dir | Out-Null
    Copy-Item "$old\config.json" $dir
}
Remove-Item $old, "$env:PUBLIC\Desktop\PortBridge.url" -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $dir | Out-Null
# Remove the old code first, so no stale files stay behind (config.json is kept).
Remove-Item "$dir\app", "$dir\panel.html" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "$PSScriptRoot\agent.py" $dir -Force
Copy-Item "$PSScriptRoot\app" $dir -Recurse -Force
# Only admins, SYSTEM and the service account may open the folder (it holds your token).
icacls $dir /inheritance:r /grant "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-19:(OI)(CI)M" | Out-Null

$action = New-ScheduledTaskAction -Execute $python.FullName -Argument "agent.py" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName MiddlewareHandler -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName MiddlewareHandler

"[InternetShortcut]`r`nURL=http://localhost:7070/" | Set-Content "$env:PUBLIC\Desktop\MiddlewareHandler.url"
Start-Sleep 2
Start-Process "http://localhost:7070/"
Write-Host "Installed. MiddlewareHandler now starts with Windows. Use the MiddlewareHandler icon on your desktop."
