#!/usr/bin/env bash
# Deploys everything to AWS: infrastructure, backend image, frontend files.
#   ./deploy.sh               infrastructure + backend + frontend
#   ./deploy.sh --skip-infra  only push new backend and frontend builds
# Needs: Terraform, AWS CLI (signed in), Docker, Node.js, jq. terraform apply asks before creating anything,
# and the resources cost money while they exist (see README.md).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
cd "$here"

if [[ "${1:-}" != "--skip-infra" ]]; then
  terraform init -input=false
  terraform apply
fi

out() { terraform output -raw "$1"; }
region="$(out region)"
repo="$(out ecr_repository_url)"

echo "== Backend image"
aws ecr get-login-password --region "$region" | docker login --username AWS --password-stdin "${repo%%/*}"
docker build --platform linux/amd64 -t "$repo:latest" "$root/backend"
docker push "$repo:latest"
aws ecs update-service --region "$region" --cluster "$(out ecs_cluster)" --service "$(out ecs_service)" \
  --force-new-deployment --output text --query "service.serviceName"

echo "== Frontend"
(cd "$root/frontend" && npm ci && npm run build)
bucket="s3://$(out frontend_bucket)"
aws s3 sync "$root/frontend/out" "$bucket" --delete --exclude "*.wasm" --exclude "*.mjs"
# Browsers only run WebAssembly and JavaScript modules served with the right content type.
aws s3 cp "$root/frontend/out" "$bucket" --recursive --exclude "*" --include "*.wasm" --content-type application/wasm
aws s3 cp "$root/frontend/out" "$bucket" --recursive --exclude "*" --include "*.mjs" --content-type text/javascript
aws cloudfront create-invalidation --distribution-id "$(out cloudfront_distribution_id)" --paths "/*" \
  --output text --query "Invalidation.Id"

echo
echo "Done. The backend takes 2-3 minutes to start (it seeds the demo data first)."
echo "App:      $(out app_url)"
if [[ "$(terraform output -json langfuse_url)" != "null" ]]; then
  echo "Langfuse: $(out langfuse_url)  (password: terraform output -raw langfuse_admin_password)"
fi
echo "Logs:     aws logs tail $(out backend_logs) --follow --region $region"
