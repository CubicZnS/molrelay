<#
.SYNOPSIS
  Register the current user MolRelay Gaussian pull worker to start at logon.
.DESCRIPTION
  This CHANGES a Scheduled Task for the current user. Review the impact with the
  operator and obtain explicit consent before running it. The worker runs in the
  interactive logon session and asks for the Worker passphrase on each logon.
  It is not a Windows Service. No files outside the task registration are changed.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install-login-task.ps1 -Url https://mini.example.ts.net:8443 -Name win01
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Url,
    [string]$Name = "win01",
    [string]$TaskName = "MolRelay Gaussian Worker"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$worker = Join-Path $root "scripts\gaussian-worker.cmd"
if (-not (Test-Path -LiteralPath $worker)) { throw "Missing $worker" }
# cmd.exe /c strips the first and last quote when a command line has more than
# two quotes (e.g. a quoting url). Wrap the whole command in an outer pair.
$argument = "/c `"`"$worker`" `"$Url`" --name $Name`""
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $argument
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Write-Host "Will register task: $TaskName"
Write-Host "  Trigger: at logon for $env:USERNAME"
Write-Host "  Action : cmd.exe $argument"
Write-Host "The worker stays in the logged-on session and prompts for the Worker passphrase."
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Description "MolRelay Gaussian 16W pull worker (interactive logon)" -Force | Out-Null
Write-Host "Registered. Remove with scripts\uninstall-login-task.ps1"
