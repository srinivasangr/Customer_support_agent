#!/usr/bin/env bash
# Runs Langfuse on AWS only when you need it: ./langfuse.sh on | off | status
# The backend checks the switch once a minute, so traces start or stop within a minute.
set -euo pipefail
cd "$(dirname "$0")"
out() { terraform output -raw "$1"; }
region="$(out region)"; instance="$(out langfuse_instance_id)"; switch="$(out langfuse_switch_parameter)"; url="$(out langfuse_url)"
[[ -n "$instance" ]] || { echo "Langfuse is not part of this deployment (enable_langfuse = false)."; exit 1; }

case "${1:-}" in
  on)
    aws ec2 start-instances --region "$region" --instance-ids "$instance" --query "StartingInstances[0].CurrentState.Name" --output text
    aws ec2 wait instance-running --region "$region" --instance-ids "$instance"
    echo "Machine running. Waiting for Langfuse to answer (2-5 minutes)..."
    for _ in $(seq 1 40); do
      curl -fs -m 10 "$url/api/public/health" >/dev/null && break
      sleep 15
    done
    aws ssm put-parameter --region "$region" --name "$switch" --value on --overwrite >/dev/null
    echo "Langfuse is on: $url" ;;
  off)
    aws ssm put-parameter --region "$region" --name "$switch" --value off --overwrite >/dev/null
    aws ec2 stop-instances --region "$region" --instance-ids "$instance" --query "StoppingInstances[0].CurrentState.Name" --output text
    echo "Langfuse is off. Traces stop within a minute; the app keeps working." ;;
  status)
    echo "Machine: $(aws ec2 describe-instances --region "$region" --instance-ids "$instance" --query 'Reservations[0].Instances[0].State.Name' --output text)" \
         "  Traces: $(aws ssm get-parameter --region "$region" --name "$switch" --query Parameter.Value --output text)   URL: $url" ;;
  *) echo "Usage: ./langfuse.sh on | off | status"; exit 1 ;;
esac
