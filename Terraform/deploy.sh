#!/usr/bin/env bash
# Deploys everything to AWS: infrastructure, backend image (Lambda), frontend files (S3 + CloudFront).
#   ./deploy.sh               infrastructure + backend + frontend
#   ./deploy.sh --skip-infra  only push new backend and frontend builds
# Needs: Terraform, AWS CLI (set AWS_PROFILE), Docker, Node.js. `terraform apply` asks before creating anything,
# unless DEPLOY_AUTO_APPROVE=1 (used by the GitHub workflow).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(dirname "$here")"
cd "$here"
out() { terraform output -raw "$1"; }

# backend.hcl names the S3 bucket with the shared state; on GitHub, TF_CLI_ARGS_init passes it instead.
if [[ -f backend.hcl ]]; then terraform init -input=false -backend-config=backend.hcl; else terraform init -input=false; fi
if [[ "${1:-}" != "--skip-infra" ]]; then
  # The Lambda function needs its image to exist first, so the image repository is created on its own.
  terraform apply -input=false -auto-approve -target=aws_ecr_repository.backend
fi
region="$(sed -n 's/^[[:space:]]*region[[:space:]]*=[[:space:]]*"\(.*\)"/\1/p' terraform.tfvars 2>/dev/null | head -1)"
region="${region:-us-east-1}"
repo="$(aws ecr describe-repositories --region "$region" --repository-names shopnest-backend --query 'repositories[0].repositoryUri' --output text)"

echo "== Backend image"
aws ecr get-login-password --region "$region" | docker login --username AWS --password-stdin "${repo%%/*}"
docker build --platform linux/amd64 --provenance=false -t "$repo:latest" "$root/backend"   # Lambda needs a plain manifest
docker push "$repo:latest"

if [[ "${1:-}" != "--skip-infra" ]]; then
  terraform apply -input=false ${DEPLOY_AUTO_APPROVE:+-auto-approve}
fi
aws lambda update-function-code --region "$region" --function-name "$(out backend_function)" --image-uri "$repo:latest" \
  --query LastUpdateStatus --output text
aws lambda wait function-updated-v2 --region "$region" --function-name "$(out backend_function)"

echo "== Frontend"
# Built in a clean copy, so a running `npm run dev` in frontend/ is not disturbed.
build="$(mktemp -d)/frontend"
mkdir -p "$build"
tar -C "$root/frontend" --exclude=node_modules --exclude=.next --exclude=out --exclude=public/moonshine \
    --exclude=.env.local -cf - . | tar -C "$build" -xf -
(cd "$build" && npm ci && npm run build)
bucket="s3://$(out frontend_bucket)"
aws s3 sync "$build/out" "$bucket" --delete --exclude "*.wasm" --exclude "*.mjs"
# Browsers only run WebAssembly and JavaScript modules served with the right content type.
aws s3 cp "$build/out" "$bucket" --recursive --exclude "*" --include "*.wasm" --content-type application/wasm
aws s3 cp "$build/out" "$bucket" --recursive --exclude "*" --include "*.mjs" --content-type text/javascript
aws cloudfront create-invalidation --distribution-id "$(out cloudfront_distribution_id)" --paths "/*" \
  --query "Invalidation.Id" --output text

echo
echo "Done."
echo "App:      $(out app_url)   (the first request loads the demo data and can take ~30 s)"
if [[ -n "$(out langfuse_url)" ]]; then
  echo "Langfuse: $(out langfuse_url)   (password: terraform output -raw langfuse_admin_password)"
  echo "          It is running now. Stop it when you're done: ./langfuse.sh off"
fi
echo "Logs:     aws logs tail $(out backend_logs) --follow --region $region"
