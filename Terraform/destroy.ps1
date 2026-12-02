# Deletes everything this project created on AWS (asks for "yes" first; cannot be undone).
# To save money without deleting, you don't need this: the backend and database cost nothing while idle,
# and `.\langfuse.ps1 off` stops the only machine that bills by the hour.
# Run .\deploy.ps1 to create everything again from scratch (new URL, fresh demo data).
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    terraform destroy
    if ($LASTEXITCODE -ne 0) { throw "terraform destroy failed. Run it again; it continues where it stopped." }
    Write-Host "Everything is deleted. Check the AWS Billing console tomorrow to confirm." -ForegroundColor Green
}
finally {
    Pop-Location
}
