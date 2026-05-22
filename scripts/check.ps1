Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Push-Location "$PSScriptRoot\..\apps\api"
try {
  python -m compileall app alembic
}
finally {
  Pop-Location
}

Push-Location "$PSScriptRoot\..\apps\web"
try {
  if (Test-Path node_modules) {
    npm run typecheck
  }
  else {
    Write-Host "Skipping web typecheck because node_modules is not installed."
  }
}
finally {
  Pop-Location
}

