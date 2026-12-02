# Puts the hosted demo back to its starting data (all chats, tickets and changes from testing are removed).
#   .\reset-demo.ps1
# Runs the same seed as local development, against the AWS database. The password is read from Terraform's
# state and never printed. Needs: $env:AWS_PROFILE, uv, and the backend installed (cd ..\backend; uv sync).
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $password = ('nonsensitive(random_password.database.result)' | terraform console).Trim('"', ' ', "`r", "`n")
    $endpoint = (terraform output -raw database_endpoint).Trim()
    if (-not $password -or -not $endpoint) { throw "Could not read the database details from Terraform. Is it deployed?" }
    $env:DATABASE_URL = "postgresql+psycopg://shopnest:$password@${endpoint}:5432/shopnest?sslmode=require"
    Push-Location ..\backend
    try { uv run python -m scripts.seed } finally { Pop-Location }
    Write-Host "The hosted demo is back to its starting data." -ForegroundColor Green
}
finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    Pop-Location
}
