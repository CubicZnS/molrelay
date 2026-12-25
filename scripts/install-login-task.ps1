<#
.SYNOPSIS
  Register the current user MolRelay Gaussian pull worker to start at logon.
.DESCRIPTION
  This CHANGES a Scheduled Task for the current user. Review the impact with the
  operator and obtain explicit consent before running it. By default the worker
  reads its Worker passphrase from Windows Credential Manager (store it first
  with scripts\windows-worker-login.py store). Use -Prompt for the earlier
  interactive passphrase prompt. It is not a Windows Service. No files outside
  the task registration are changed.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install-login-task.ps1 -Url https://mini.example.ts.net:8443 -Name win01
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install-login-task.ps1 -Url https://mini.example.ts.net:8443 -Name win01 -Prompt
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Url,
    [string]$Name = "win01",
    [string]$TaskName = "MolRelay Gaussian Worker",
    [string]$CredentialTarget = "MolRelay/win01-worker",
    [switch]$Prompt
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
if ($Prompt) {
    $worker = Join-Path $root "scripts\gaussian-worker.cmd"
    if (-not (Test-Path -LiteralPath $worker)) { throw "Missing $worker" }
    # cmd.exe /c strips the first and last quote when a command line has more than
    # two quotes (e.g. a quoting url). Wrap the whole command in an outer pair.
    $argument = "/c `"`"$worker`" `"$Url`" --name $Name`""
    $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $argument -WorkingDirectory $root
    $description = "MolRelay Gaussian 16W pull worker (interactive logon, passphrase prompt)"
    Write-Host "  Action : cmd.exe $argument"
    Write-Host "The worker prompts for the Worker passphrase on each logon."
} else {
    $pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
    $login = Join-Path $root "scripts\windows-worker-login.py"
    if (-not (Test-Path -LiteralPath $pythonw)) { throw "Missing $pythonw (run scripts\setup.cmd first)" }
    if (-not (Test-Path -LiteralPath $login)) { throw "Missing $login" }
    $argument = "`"$login`" run `"$Url`" --name $Name --target `"$CredentialTarget`""
    $action = New-ScheduledTaskAction -Execute $pythonw -Argument $argument -WorkingDirectory $root
    $description = "MolRelay Gaussian 16W pull worker (interactive logon, Windows Credential Manager)"
    Write-Host "  Action : $pythonw $argument"
    Write-Host "The worker reads the Worker passphrase from Windows Credential Manager target '$CredentialTarget'."
    Write-Host "If it is missing, store it first: .venv\Scripts\python.exe scripts\windows-worker-login.py store `"$CredentialTarget`""
}
Write-Host "Will register task: $TaskName"
Write-Host "  Trigger: at logon for $env:USERNAME"
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Description $description -Force | Out-Null
Write-Host "Registered. Remove with scripts\uninstall-login-task.ps1 (the credential, if any, is kept)."
