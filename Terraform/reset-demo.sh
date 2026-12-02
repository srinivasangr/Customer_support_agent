#!/usr/bin/env bash
# Puts the hosted demo back to its starting data (all chats, tickets and changes from testing are removed).
# Runs the same seed as local development, against the AWS database. The password is read from Terraform's
# state and never printed. Needs: AWS_PROFILE (or AWS credentials), uv.
set -euo pipefail
cd "$(dirname "$0")"
password="$(echo 'nonsensitive(random_password.database.result)' | terraform console | tr -d '"\r')"
endpoint="$(terraform output -raw database_endpoint)"
[[ -n "$password" && -n "$endpoint" ]] || { echo "Could not read the database details from Terraform. Is it deployed?"; exit 1; }
cd ../backend
uv sync --frozen --no-dev >/dev/null
DATABASE_URL="postgresql+psycopg://shopnest:${password}@${endpoint}:5432/shopnest?sslmode=require" uv run python -m scripts.seed
echo "The hosted demo is back to its starting data."
