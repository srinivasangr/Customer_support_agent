# Deploys everything to AWS: infrastructure, backend image, frontend files.
#   .\deploy.ps1              infrastructure + backend + frontend
#   .\deploy.ps1 -SkipInfra   only push new backend and frontend builds
# Needs: Terraform, AWS CLI (signed in), Docker Desktop running, Node.js. terraform apply asks before
# creating anything, and the resources cost money while they exist (see README.md).
param([switch]$SkipInfra)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = Split-Path -Parent $here

function Invoke-Step($what, [scriptblock]$action) {
    Write-Host "`n== $what" -ForegroundColor Cyan
    & $action
    if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

Push-Location $here
try {
    if (-not $SkipInfra) {
        Invoke-Step "Terraform init" { terraform init -input=false }
        Invoke-Step "Terraform apply" { terraform apply }
    }
    $out = terraform output -json | ConvertFrom-Json
    $region = $out.region.value
    $repo = $out.ecr_repository_url.value
    $registry = $repo.Split("/")[0]

    Invoke-Step "Log in to ECR" {
        aws ecr get-login-password --region $region | docker login --username AWS --password-stdin $registry
    }
    Invoke-Step "Build and push the backend image" {
        docker build --platform linux/amd64 -t "${repo}:latest" "$root\backend"
        if ($LASTEXITCODE -ne 0) { return }
        docker push "${repo}:latest"
    }
    Invoke-Step "Restart the backend" {
        aws ecs update-service --region $region --cluster $out.ecs_cluster.value --service $out.ecs_service.value `
            --force-new-deployment --output text --query "service.serviceName"
    }

    Invoke-Step "Build the frontend" {
        Push-Location "$root\frontend"
        try { npm ci; if ($LASTEXITCODE -eq 0) { npm run build } } finally { Pop-Location }
    }
    $bucket = "s3://$($out.frontend_bucket.value)"
    Invoke-Step "Upload the frontend" {
        aws s3 sync "$root\frontend\out" $bucket --delete --exclude "*.wasm" --exclude "*.mjs"
        if ($LASTEXITCODE -ne 0) { return }
        # Browsers only run WebAssembly and JavaScript modules served with the right content type.
        aws s3 cp "$root\frontend\out" $bucket --recursive --exclude "*" --include "*.wasm" --content-type application/wasm
        if ($LASTEXITCODE -ne 0) { return }
        aws s3 cp "$root\frontend\out" $bucket --recursive --exclude "*" --include "*.mjs" --content-type text/javascript
    }
    Invoke-Step "Clear the CDN cache" {
        aws cloudfront create-invalidation --distribution-id $out.cloudfront_distribution_id.value --paths "/*" `
            --output text --query "Invalidation.Id"
    }

    Write-Host "`nDone. The backend takes 2-3 minutes to start (it seeds the demo data first)." -ForegroundColor Green
    Write-Host "App:      $($out.app_url.value)"
    if ($out.langfuse_url.value) {
        Write-Host "Langfuse: $($out.langfuse_url.value)  (user $($out.langfuse_admin_email.value); password: terraform output -raw langfuse_admin_password)"
        Write-Host "          The first start of Langfuse takes about 5 minutes."
    }
    Write-Host "Logs:     aws logs tail $($out.backend_logs.value) --follow --region $region"
}
finally {
    Pop-Location
}
