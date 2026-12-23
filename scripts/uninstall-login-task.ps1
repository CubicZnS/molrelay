<#
.SYNOPSIS
  Remove the MolRelay Gaussian logon task registered by install-login-task.ps1.
#>
[CmdletBinding()]
param([string]$TaskName = "MolRelay Gaussian Worker")
$ErrorActionPreference = "Stop"
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $task) { Write-Host "Task not found: $TaskName"; exit 0 }
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Host "Removed task: $TaskName"
