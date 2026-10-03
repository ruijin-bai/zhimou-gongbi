$node = (Get-Command node -ErrorAction Stop).Source
$guardian = Join-Path $PSScriptRoot "dev-guardian.js"
Start-Process -FilePath $node -ArgumentList $guardian -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
Write-Host "Zhimou dev guardian started from this workspace. You can close this window; front/back end will auto-restart if they crash."
