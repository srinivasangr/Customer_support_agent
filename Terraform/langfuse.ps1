# Runs Langfuse on AWS only when you need it.
#   .\langfuse.ps1 on       start the machine, wait until Langfuse answers, then tell the backend to send traces
#   .\langfuse.ps1 off      tell the backend to stop sending traces, then stop the machine (stops its hourly cost)
#   .\langfuse.ps1 status
# The backend checks the switch once a minute, so traces start or stop within a minute.
param([Parameter(Mandatory)][ValidateSet("on", "off", "status")][string]$Action)
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $region = (terraform output -raw region).Trim()
    $instance = (terraform output -raw langfuse_instance_id).Trim()
    $switch = (terraform output -raw langfuse_switch_parameter).Trim()
    $url = (terraform output -raw langfuse_url).Trim()
    if (-not $instance) { throw "Langfuse is not part of this deployment (enable_langfuse = false)." }

    switch ($Action) {
        "on" {
            aws ec2 start-instances --region $region --instance-ids $instance --query "StartingInstances[0].CurrentState.Name" --output text
            aws ec2 wait instance-running --region $region --instance-ids $instance
            Write-Host "Machine running. Waiting for Langfuse to answer (2-5 minutes)..."
            $deadline = (Get-Date).AddMinutes(10)
            do {
                Start-Sleep -Seconds 15
                $code = try { (Invoke-WebRequest "$url/api/public/health" -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 0 }
            } while ($code -ne 200 -and (Get-Date) -lt $deadline)
            if ($code -ne 200) { Write-Warning "Langfuse is not answering yet; the switch is turned on anyway. Check again in a few minutes." }
            aws ssm put-parameter --region $region --name $switch --value on --overwrite --query "Version" --output text | Out-Null
            Write-Host "Langfuse is on: $url" -ForegroundColor Green
        }
        "off" {
            aws ssm put-parameter --region $region --name $switch --value off --overwrite --query "Version" --output text | Out-Null
            aws ec2 stop-instances --region $region --instance-ids $instance --query "StoppingInstances[0].CurrentState.Name" --output text
            Write-Host "Langfuse is off. Traces stop within a minute; the app keeps working." -ForegroundColor Green
        }
        "status" {
            $state = aws ec2 describe-instances --region $region --instance-ids $instance --query "Reservations[0].Instances[0].State.Name" --output text
            $value = aws ssm get-parameter --region $region --name $switch --query "Parameter.Value" --output text
            Write-Host "Machine: $state   Traces: $value   URL: $url"
        }
    }
}
finally {
    Pop-Location
}
