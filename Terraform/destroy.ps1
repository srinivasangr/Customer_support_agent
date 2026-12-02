# Stops the AWS deployment.
#   .\destroy.ps1           delete everything (terraform destroy; asks for "yes" first). Cannot be undone.
#   .\destroy.ps1 -Pause    keep everything, stop what bills by the hour: backend task, database, Langfuse machine.
#   .\destroy.ps1 -Resume   start them again after a pause.
# Paused, the load balancer, public IPs and storage still cost about $1 a day. RDS restarts by itself after 7 days.
param([switch]$Pause, [switch]$Resume)
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (-not ($Pause -or $Resume)) {
        terraform destroy
        if ($LASTEXITCODE -ne 0) { throw "terraform destroy failed (exit $LASTEXITCODE). Run it again; it continues where it stopped." }
        Write-Host "Everything is deleted." -ForegroundColor Green
        return
    }

    $out = terraform output -json | ConvertFrom-Json
    $region = $out.region.value
    $cluster = $out.ecs_cluster.value
    $service = $out.ecs_service.value
    $database = "shopnest"
    $langfuse = $out.langfuse_instance_id.value

    if ($Pause) {
        aws ecs update-service --region $region --cluster $cluster --service $service --desired-count 0 --query "service.desiredCount"
        aws rds stop-db-instance --region $region --db-instance-identifier $database --query "DBInstance.DBInstanceStatus"
        if ($langfuse) { aws ec2 stop-instances --region $region --instance-ids $langfuse --query "StoppingInstances[0].CurrentState.Name" }
        Write-Host "Paused. Resume with .\destroy.ps1 -Resume" -ForegroundColor Green
    }
    else {
        aws rds start-db-instance --region $region --db-instance-identifier $database --query "DBInstance.DBInstanceStatus"
        if ($langfuse) { aws ec2 start-instances --region $region --instance-ids $langfuse --query "StartingInstances[0].CurrentState.Name" }
        Write-Host "Waiting for the database (about 5 minutes)..."
        aws rds wait db-instance-available --region $region --db-instance-identifier $database
        aws ecs update-service --region $region --cluster $cluster --service $service --desired-count 1 --query "service.desiredCount"
        Write-Host "Resumed. The backend is up in 2-3 minutes: $($out.app_url.value)" -ForegroundColor Green
    }
}
finally {
    Pop-Location
}
