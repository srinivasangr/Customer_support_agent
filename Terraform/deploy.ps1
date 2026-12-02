# Deploys everything to AWS: infrastructure, backend image (Lambda), frontend files (S3 + CloudFront).
#   .\deploy.ps1              infrastructure + backend + frontend
#   .\deploy.ps1 -SkipInfra   only push new backend and frontend builds
#   -AutoApprove              apply the infrastructure plan without asking (for automation)
# Needs: Terraform, AWS CLI (set $env:AWS_PROFILE), Docker Desktop running, Node.js.
# `terraform apply` shows the plan and asks before creating anything.
param([switch]$SkipInfra, [switch]$AutoApprove)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = Split-Path -Parent $here

# Runs an external program; fails only on its exit code (progress text on stderr is not an error).
function Invoke-Step($what, [scriptblock]$action) {
    Write-Host "`n== $what" -ForegroundColor Cyan
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $action 2>&1 | ForEach-Object { "$_" } | Out-Host } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

function Get-Output($name) { (terraform output -raw $name).Trim() }

Push-Location $here
try {
    # backend.hcl names the S3 bucket that holds the shared state (written by the one-time setup in github/).
    $backendConfig = if (Test-Path backend.hcl) { "-backend-config=backend.hcl" } else { $null }
    Invoke-Step "Terraform init" { terraform init -input=false $backendConfig }
    if (-not $SkipInfra) {
        # The Lambda function needs its image to exist first, so the image repository is created on its own.
        Invoke-Step "Create the image repository" { terraform apply -input=false -auto-approve -target="aws_ecr_repository.backend" }
    }
    $region = "us-east-1"
    if (Test-Path terraform.tfvars) {
        $match = Select-String -Path terraform.tfvars -Pattern '^\s*region\s*=\s*"(.+)"'
        if ($match) { $region = $match.Matches[0].Groups[1].Value }
    }
    $repo = (aws ecr describe-repositories --region $region --repository-names shopnest-backend --query "repositories[0].repositoryUri" --output text).Trim()

    Invoke-Step "Log in to ECR" {
        # Through cmd: Windows PowerShell 5.1 re-encodes piped text, which the registry rejects (400 Bad Request).
        cmd /c "aws ecr get-login-password --region $region | docker login --username AWS --password-stdin $($repo.Split('/')[0])"
    }
    # --provenance=false: Lambda accepts only plain image manifests.
    Invoke-Step "Build the backend image" { docker build --platform linux/amd64 --provenance=false -t "${repo}:latest" "$root\backend" }
    Invoke-Step "Push the backend image" { docker push "${repo}:latest" }

    if (-not $SkipInfra) {
        $approve = if ($AutoApprove) { "-auto-approve" } else { $null }   # $null is left out of the command
        Invoke-Step "Create or update the infrastructure (review the plan, then type yes)" { terraform apply -input=false $approve }
    }
    $function = Get-Output backend_function
    Invoke-Step "Load the new image into Lambda" {
        aws lambda update-function-code --region $region --function-name $function --image-uri "${repo}:latest" --query "LastUpdateStatus" --output text
        aws lambda wait function-updated-v2 --region $region --function-name $function
    }

    # Built in a clean copy, so a running `npm run dev` in frontend/ is not disturbed.
    $build = Join-Path ([IO.Path]::GetTempPath()) "shopnest-frontend-build"
    Invoke-Step "Build the frontend" {
        if (Test-Path $build) { Remove-Item -Recurse -Force $build }
        robocopy "$root\frontend" $build /E /XD node_modules .next out moonshine /XF .env.local /NFL /NDL /NJH /NJS /NP | Out-Null
        $global:LASTEXITCODE = 0   # robocopy returns non-zero codes on success
        Push-Location $build
        try { npm ci; if ($LASTEXITCODE -eq 0) { npm run build } } finally { Pop-Location }
    }
    $bucket = "s3://$(Get-Output frontend_bucket)"
    Invoke-Step "Upload the frontend" {
        aws s3 sync "$build\out" $bucket --delete --exclude "*.wasm" --exclude "*.mjs"
        # Browsers only run WebAssembly and JavaScript modules served with the right content type.
        aws s3 cp "$build\out" $bucket --recursive --exclude "*" --include "*.wasm" --content-type application/wasm
        aws s3 cp "$build\out" $bucket --recursive --exclude "*" --include "*.mjs" --content-type text/javascript
    }
    Invoke-Step "Clear the CDN cache" {
        aws cloudfront create-invalidation --distribution-id (Get-Output cloudfront_distribution_id) --paths "/*" --query "Invalidation.Id" --output text
    }

    Write-Host "`nDone." -ForegroundColor Green
    Write-Host "App:      $(Get-Output app_url)   (the first request loads the demo data and can take ~30 s)"
    $langfuse = Get-Output langfuse_url
    if ($langfuse) {
        Write-Host "Langfuse: $langfuse   (user $(Get-Output langfuse_admin_email); password: terraform output -raw langfuse_admin_password)"
        Write-Host "          It is running now. Stop it when you're done: .\langfuse.ps1 off"
    }
    Write-Host "Logs:     aws logs tail $(Get-Output backend_logs) --follow --region $region"
}
finally {
    Pop-Location
}
