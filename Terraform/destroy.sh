#!/usr/bin/env bash
# Stops the AWS deployment.
#   ./destroy.sh            delete everything (terraform destroy; asks for "yes" first). Cannot be undone.
#   ./destroy.sh --pause    keep everything, stop what bills by the hour: backend task, database, Langfuse machine.
#   ./destroy.sh --resume   start them again after a pause.
# Paused, the load balancer, public IPs and storage still cost about $1 a day. RDS restarts by itself after 7 days.
set -euo pipefail
cd "$(dirname "$0")"

if [[ -z "${1:-}" ]]; then
  terraform destroy
  echo "Everything is deleted."
  exit 0
fi

out() { terraform output -raw "$1" 2>/dev/null || true; }
region="$(out region)"; cluster="$(out ecs_cluster)"; service="$(out ecs_service)"; langfuse="$(out langfuse_instance_id)"

case "$1" in
  --pause)
    aws ecs update-service --region "$region" --cluster "$cluster" --service "$service" --desired-count 0 --query service.desiredCount
    aws rds stop-db-instance --region "$region" --db-instance-identifier shopnest --query DBInstance.DBInstanceStatus
    [[ -n "$langfuse" ]] && aws ec2 stop-instances --region "$region" --instance-ids "$langfuse" --query "StoppingInstances[0].CurrentState.Name"
    echo "Paused. Resume with ./destroy.sh --resume" ;;
  --resume)
    aws rds start-db-instance --region "$region" --db-instance-identifier shopnest --query DBInstance.DBInstanceStatus
    [[ -n "$langfuse" ]] && aws ec2 start-instances --region "$region" --instance-ids "$langfuse" --query "StartingInstances[0].CurrentState.Name"
    echo "Waiting for the database (about 5 minutes)..."
    aws rds wait db-instance-available --region "$region" --db-instance-identifier shopnest
    aws ecs update-service --region "$region" --cluster "$cluster" --service "$service" --desired-count 1 --query service.desiredCount
    echo "Resumed. The backend is up in 2-3 minutes: $(out app_url)" ;;
  *) echo "Usage: ./destroy.sh [--pause | --resume]"; exit 1 ;;
esac
