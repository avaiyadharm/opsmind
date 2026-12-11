#!/usr/bin/env bash
# Run database migrations and integration tests exclusively on throwaway loopback services.
set -euo pipefail
repo="${1:-.}"
python_bin="$(pwd)/.venv/bin/python"
pg_password="$("$python_bin" -c 'import secrets; print(secrets.token_hex(24))')"
containers=()
cleanup() { for id in "${containers[@]:-}"; do [ -z "$id" ] || docker stop -t 2 "$id" >/dev/null; done; }
trap cleanup EXIT
pg="$(POSTGRES_PASSWORD="$pg_password" docker run -d --rm --pull=never --memory=400m --cpus=1 -e POSTGRES_PASSWORD \
  --tmpfs /var/lib/postgresql/data -p 127.0.0.1::5432 postgres:16.6-alpine)"
containers+=("$pg")
redis="$(docker run -d --rm --pull=never --memory=140m --cpus=1 -p 127.0.0.1::6379 redis:7.4-alpine redis-server --save '' --appendonly no)"
containers+=("$redis")
for _ in {1..60}; do docker exec "$pg" pg_isready -h 127.0.0.1 -q && break; sleep 1; done
pg_binding="$(docker port "$pg" 5432/tcp)"
redis_binding="$(docker port "$redis" 6379/tcp)"
export OPSMIND_TEST_DATABASE_URL="postgresql+asyncpg://postgres:$pg_password@$pg_binding/postgres"
export OPSMIND_TEST_REDIS_URL="redis://$redis_binding/15"
export HF_HUB_OFFLINE=1 OPSMIND_EMBEDDING_BACKEND=hashing OPSMIND_LLM_PROVIDER=deterministic
cd "$repo"
"$python_bin" -m pytest backend/tests tests/integration -q -p no:logging --tb=short
