#!/usr/bin/env bash
# Build and verify an isolated Compose stack. All data volumes belong to the test project.
# Run from the repository root. Set OPSMIND_COMPOSE_PULL=1 to fetch runtime images.
set -euo pipefail
repo="$PWD"
scratch="$(mktemp -d)"
project="opsmind-v2-check-$RANDOM-$RANDOM"
python3 - "$scratch" <<'PY'
from pathlib import Path
import secrets
import sys
temp = Path(sys.argv[1])
env = temp / "check.env"
env.write_text(
    f"POSTGRES_PASSWORD={secrets.token_hex(24)}\nOPSMIND_JWT_SECRET={secrets.token_hex(48)}\n"
    "OPSMIND_EMBEDDING_BACKEND=hashing\nOPSMIND_LLM_PROVIDER=deterministic\n"
)
env.chmod(0o600)
PY
cat > "$scratch/override.yml" <<'YAML'
services:
  backend:
    image: opsmind-v2-local-backend:verification
    ports: !override ["127.0.0.1::8000"]
  ml-worker:
    image: opsmind-v2-local-backend:verification
  ai-worker:
    image: opsmind-v2-local-backend:verification
  frontend:
    image: opsmind-v2-local-frontend:verification
    ports: !override ["127.0.0.1::3000"]
YAML
compose() { docker compose --env-file "$scratch/check.env" -p "$project" -f "$repo/docker-compose.yml" -f "$scratch/override.yml" "$@"; }
cleanup() { compose down -v >/dev/null 2>&1 || true; rm -rf "$scratch"; }
trap cleanup EXIT
if [ "${OPSMIND_COMPOSE_PULL:-0}" = 1 ]; then
  compose pull postgres redis qdrant
fi
compose build backend frontend
compose up -d --no-build --pull never --wait --wait-timeout 150
backend="$(compose port backend 8000)"
frontend="$(compose port frontend 3000)"
curl --fail --silent -o /dev/null "http://$backend/ready"
curl --fail --silent --retry 10 --retry-connrefused --retry-delay 1 -o /dev/null "http://$frontend/login"
[ "$(curl --silent -o /dev/null -w "%{http_code}" "http://$frontend/api/v1/auth/me")" = "401" ]
compose ps --format '{{.Service}} {{.State}} {{.Health}}'
