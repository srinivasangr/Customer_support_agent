#!/usr/bin/env bash
# One-time local setup (macOS / Linux).
#   ./setup.sh             app database (PostgreSQL + pgvector) only
#   ./setup.sh --langfuse  also self-hosted Langfuse on http://localhost:3001
set -euo pipefail
cd "$(dirname "$0")"

for command in uv npm docker openssl; do
  command -v "$command" >/dev/null || { echo "$command was not found. Please install it first."; exit 1; }
done

set_env() {  # set_env FILE NAME VALUE
  if grep -q "^$2=" "$1"; then sed -i.bak "s|^$2=.*|$2=$3|" "$1" && rm -f "$1.bak"; else echo "$2=$3" >> "$1"; fi
}

echo "1/5  Secrets for the local services"
if [ ! -f infra/.env ]; then
  cat > infra/.env <<EOF
DB_PASSWORD=$(openssl rand -hex 16)
LANGFUSE_SALT=$(openssl rand -hex 32)
LANGFUSE_ENCRYPTION_KEY=$(openssl rand -hex 32)
LANGFUSE_NEXTAUTH_SECRET=$(openssl rand -hex 32)
CLICKHOUSE_PASSWORD=$(openssl rand -hex 16)
MINIO_PASSWORD=$(openssl rand -hex 16)
REDIS_PASSWORD=$(openssl rand -hex 16)
LANGFUSE_ADMIN_EMAIL=admin@shopnest.local
LANGFUSE_ADMIN_PASSWORD=$(openssl rand -hex 8)
LANGFUSE_PUBLIC_KEY=pk-lf-$(openssl rand -hex 8)
LANGFUSE_SECRET_KEY=sk-lf-$(openssl rand -hex 16)
EOF
fi
set -a; . infra/.env; set +a

echo "2/5  Starting Docker services"
compose=(docker compose -f infra/docker-compose.yml --env-file infra/.env)
[ "${1:-}" = "--langfuse" ] && compose+=(--profile langfuse)
"${compose[@]}" up -d
until "${compose[@]}" exec -T db pg_isready -U shopnest -d shopnest >/dev/null 2>&1; do sleep 2; done

echo "3/5  Backend settings and packages"
[ -f backend/.env ] || cp backend/.env.example backend/.env
set_env backend/.env DATABASE_URL "postgresql+psycopg://shopnest:${DB_PASSWORD}@127.0.0.1:5433/shopnest"
if [ "${1:-}" = "--langfuse" ]; then
  set_env backend/.env LANGFUSE_PUBLIC_KEY "$LANGFUSE_PUBLIC_KEY"
  set_env backend/.env LANGFUSE_SECRET_KEY "$LANGFUSE_SECRET_KEY"
  set_env backend/.env LANGFUSE_BASE_URL "http://localhost:3001"
  set_env backend/.env LANGFUSE_PROJECT_ID "shopnest-support"
fi
(cd backend && uv sync && echo "4/5  Demo data" && uv run python -m scripts.seed)

echo "5/5  Frontend packages"
[ -f frontend/.env.local ] || echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > frontend/.env.local
(cd frontend && npm install)

grep -q "^LLM_API_KEY=." backend/.env || echo "WARNING: add your model key to backend/.env (LLM_API_KEY) before chatting."
echo
echo "Ready. Start the app in two terminals:"
echo "  cd backend  && uv run uvicorn app.main:app --reload"
echo "  cd frontend && npm run dev        then open http://localhost:3000"
[ "${1:-}" = "--langfuse" ] && echo "Langfuse: http://localhost:3001  ($LANGFUSE_ADMIN_EMAIL / $LANGFUSE_ADMIN_PASSWORD)"
