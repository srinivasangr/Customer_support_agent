# One-time local setup (Windows PowerShell).
#   .\setup.ps1            app database (PostgreSQL + pgvector) only
#   .\setup.ps1 -Langfuse  also self-hosted Langfuse on http://localhost:3001
param([switch]$Langfuse)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

function Require($command, $hint) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { throw "$command was not found. $hint" }
}

function New-Secret([int]$bytes = 32) {
    $buffer = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    -join ($buffer | ForEach-Object { $_.ToString("x2") })
}

function Read-EnvFile($path) {
    $values = @{}
    foreach ($line in Get-Content $path) {
        if ($line -match '^\s*([A-Z_]+)=(.*)$') { $values[$Matches[1]] = $Matches[2] }
    }
    $values
}

function Set-EnvValue($path, $name, $value) {
    $lines = @(Get-Content $path)
    if ($lines -match "^$name=") { $lines = $lines -replace "^$name=.*", "$name=$value" } else { $lines += "$name=$value" }
    Write-Utf8 $path $lines
}

# Plain UTF-8 without a byte-order mark: PowerShell 5.1's "-Encoding utf8" adds one, which breaks .env parsers.
function Write-Utf8($path, $lines) {
    [IO.File]::WriteAllLines($path, [string[]]$lines)
}

# Runs an external program and fails only on its exit code. Windows PowerShell would otherwise treat any
# progress text the program writes to stderr (docker pulls, uv, npm) as an error.
function Invoke-Native([scriptblock]$command, $what) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $command 2>&1 | ForEach-Object { "$_" } | Out-Host } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)." }
}

Require uv "Install it from https://docs.astral.sh/uv/"
Require npm "Install Node.js 20 or newer."
Require docker "Install Docker Desktop and start it."

Write-Host "1/5  Secrets for the local services"
$infraEnv = Join-Path $root "infra\.env"
if (-not (Test-Path $infraEnv)) {
    Write-Utf8 $infraEnv @(
        "DB_PASSWORD=$(New-Secret 16)",
        "LANGFUSE_SALT=$(New-Secret)",
        "LANGFUSE_ENCRYPTION_KEY=$(New-Secret)",
        "LANGFUSE_NEXTAUTH_SECRET=$(New-Secret)",
        "CLICKHOUSE_PASSWORD=$(New-Secret 16)",
        "MINIO_PASSWORD=$(New-Secret 16)",
        "REDIS_PASSWORD=$(New-Secret 16)",
        "LANGFUSE_ADMIN_EMAIL=admin@shopnest.local",
        "LANGFUSE_ADMIN_PASSWORD=$(New-Secret 8)",
        "LANGFUSE_PUBLIC_KEY=pk-lf-$(New-Secret 8)",
        "LANGFUSE_SECRET_KEY=sk-lf-$(New-Secret 16)"
    )
}
$secrets = Read-EnvFile $infraEnv

Write-Host "2/5  Starting Docker services"
$compose = @("compose", "-f", (Join-Path $root "infra\docker-compose.yml"), "--env-file", $infraEnv)
if ($Langfuse) { $compose += @("--profile", "langfuse") }
Invoke-Native { docker @compose up -d } "Starting Docker services (is Docker Desktop running?)"
$ErrorActionPreference = "Continue"
do { Start-Sleep -Seconds 2; docker @compose exec -T db pg_isready -U shopnest -d shopnest 2>&1 | Out-Null } while ($LASTEXITCODE -ne 0)
$ErrorActionPreference = "Stop"

Write-Host "3/5  Backend settings and packages"
$backendEnv = Join-Path $root "backend\.env"
if (-not (Test-Path $backendEnv)) { Copy-Item (Join-Path $root "backend\.env.example") $backendEnv }
Set-EnvValue $backendEnv "DATABASE_URL" "postgresql+psycopg://shopnest:$($secrets.DB_PASSWORD)@127.0.0.1:5433/shopnest"
if ($Langfuse) {
    Set-EnvValue $backendEnv "LANGFUSE_PUBLIC_KEY" $secrets.LANGFUSE_PUBLIC_KEY
    Set-EnvValue $backendEnv "LANGFUSE_SECRET_KEY" $secrets.LANGFUSE_SECRET_KEY
    Set-EnvValue $backendEnv "LANGFUSE_BASE_URL" "http://localhost:3001"
    Set-EnvValue $backendEnv "LANGFUSE_PROJECT_ID" "shopnest-support"
}
Push-Location (Join-Path $root "backend")
Invoke-Native { uv sync } "Installing backend packages"
Write-Host "4/5  Demo data"
Invoke-Native { uv run python -m scripts.seed } "Seeding the demo data"
Pop-Location

Write-Host "5/5  Frontend packages"
$frontendEnv = Join-Path $root "frontend\.env.local"
if (-not (Test-Path $frontendEnv)) { Write-Utf8 $frontendEnv @("NEXT_PUBLIC_API_URL=http://localhost:8000") }
Push-Location (Join-Path $root "frontend")
Invoke-Native { npm install } "Installing frontend packages"
Pop-Location

if (-not (Read-EnvFile $backendEnv).LLM_API_KEY) {
    Write-Warning "Add your model key to backend\.env (LLM_API_KEY) before chatting."
}
Write-Host ""
Write-Host "Ready. Start the app in two terminals:"
Write-Host "  cd backend;  uv run uvicorn app.main:app --reload --loop asyncio:SelectorEventLoop"
Write-Host "  cd frontend; npm run dev        then open http://localhost:3000"
if ($Langfuse) {
    Write-Host "Langfuse: http://localhost:3001  ($($secrets.LANGFUSE_ADMIN_EMAIL) / $($secrets.LANGFUSE_ADMIN_PASSWORD))"
}
