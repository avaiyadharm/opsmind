#!/usr/bin/env bash
# Boot an isolated OpsMind stack (temp SQLite DB, in-process workers, offline embeddings, no LLM),
# seed it, stream simulated telemetry and run the Playwright suite. Used by CI; safe to run locally:
# it uses its own ports, database and credentials file and never touches .demo-credentials or data/.
#   API_PORT=18000 WEB_PORT=13000 scripts/ci_e2e.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_PORT="${API_PORT:-18000}"; WEB_PORT="${WEB_PORT:-13000}"
PY="${PYTHON:-$ROOT/.venv/bin/python}"; [ -x "$PY" ] || PY=python
WORK="$(mktemp -d)"; PIDS=()
cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; rm -rf "$WORK"; }
trap cleanup EXIT

export OPSMIND_ENV=development OPSMIND_JWT_SECRET="e2e-$(date +%s)-$RANDOM-not-a-real-secret"
export OPSMIND_DATABASE_URL="sqlite+aiosqlite:///$WORK/e2e.db" OPSMIND_QDRANT_PATH="$WORK/qdrant"
export OPSMIND_EMBEDDING_BACKEND=hashing OPSMIND_LLM_PROVIDER=deterministic OPSMIND_REDIS_URL=
export OPSMIND_CORS_ORIGINS="[\"http://localhost:$WEB_PORT\"]" OPSMIND_DEMO_CREDENTIALS_FILE="$WORK/creds.json"
export PYTHONPATH="$ROOT/backend:$ROOT"
cd "$ROOT"
[ -f artifacts/models/registry.json ] || "$PY" -m ml_engine.training.train --steps 4000 >/dev/null

"$PY" scripts/seed.py
"$PY" -m uvicorn app.main:create_app --factory --port "$API_PORT" >"$WORK/api.log" 2>&1 & PIDS+=($!)
for _ in $(seq 1 60); do curl -sf "http://localhost:$API_PORT/health" >/dev/null && break; sleep 1; done

cd frontend
if [ "${OPSMIND_E2E_REUSE_BUILD:-0}" != "1" ]; then
BACKEND_URL="http://localhost:$API_PORT" NEXT_PUBLIC_WS_URL="" npx next build >"$WORK/build.log" 2>&1 \
  || { tail -50 "$WORK/build.log"; exit 1; }
fi
npx next start -p "$WEB_PORT" >"$WORK/web.log" 2>&1 & PIDS+=($!)
for _ in $(seq 1 60); do curl -sf "http://localhost:$WEB_PORT/login" >/dev/null && break; sleep 1; done
cd "$ROOT"

KEY="$("$PY" -c "import json;print(json.load(open('$WORK/creds.json'))['enrollment_key'])")"
"$PY" scripts/simulate.py --api "http://localhost:$API_PORT" --enrollment-key "$KEY" --backfill 10 --speed 4 --duration 150 >"$WORK/sim.log" 2>&1 & PIDS+=($!)
sleep 100   # let the demo scenarios open incidents

cd frontend
CREDS_FILE="$WORK/creds.json" E2E_BASE_URL="http://localhost:$WEB_PORT" npx playwright test --reporter=line \
  || { echo "--- api log"; tail -40 "$WORK/api.log"; exit 1; }
if [ -n "${SCREENSHOTS_DIR:-}" ]; then
  CREDS_FILE="$WORK/creds.json" E2E_BASE_URL="http://localhost:$WEB_PORT" npx playwright test --config playwright.screens.config.ts
fi
