#!/usr/bin/env bash
# Deletes everything this project created on AWS (asks for "yes" first; cannot be undone).
# To save money without deleting: the backend and database cost nothing while idle, and
# ./langfuse.sh off stops the only machine that bills by the hour.
set -euo pipefail
cd "$(dirname "$0")"
terraform destroy
echo "Everything is deleted. Check the AWS Billing console tomorrow to confirm."
