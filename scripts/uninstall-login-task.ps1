<#
.SYNOPSIS
  Remove the MolRelay Gaussian logon task registered by install-login-task.ps1.
.DESCRIPTION
  The Windows Credential Manager entry is left in place. Remove it separately with
  .venv\Scripts\python.exe scripts\windows-worker-login.py delete MolRelay/win01-worker
#>
[CmdletBinding()]
param([string]$TaskName = "MolRelay Gaussian Worker")
$ErrorActionPreference = "Stop"
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $task) { Write-Host "Task not found: $TaskName"; exit 0 }
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "Removed task: $TaskName (stored Windows credential, if any, was kept)"
