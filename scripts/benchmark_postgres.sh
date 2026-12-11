#!/usr/bin/env bash
# Run the HTTP ingestion burst on a fresh, loopback-only PostgreSQL container.
set -euo pipefail

python_bin="${PYTHON:-.venv/bin/python}"
report_dir="${1:?Provide an output directory}"
password="$("$python_bin" -c 'import secrets; print(secrets.token_hex(24))')"
container="$(POSTGRES_PASSWORD="$password" docker run --detach --rm --pull=never \
  --memory=400m --cpus=1 -e POSTGRES_PASSWORD --tmpfs /var/lib/postgresql/data \
  -p 127.0.0.1::5432 postgres:16.6-alpine)"
trap 'docker stop "$container" >/dev/null' EXIT
for _ in {1..60}; do
  docker exec "$container" pg_isready -h 127.0.0.1 -q && break
  sleep 1
done
binding="$(docker port "$container" 5432/tcp)"
export OPSMIND_BENCH_DATABASE_URL="postgresql+asyncpg://postgres:$password@$binding/postgres"
"$python_bin" scripts/benchmark.py --ingest-only --output-dir "$report_dir"
