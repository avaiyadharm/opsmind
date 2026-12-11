#!/usr/bin/env bash
# Record the real app with a fresh database, synthetic models and loopback-only services.
set -euo pipefail
umask 077
root="$(cd "$(dirname "$0")/.." && pwd)"
python="${OPSMIND_DEMO_PYTHON:-$root/.venv/bin/python}"
encoder="${FFMPEG:-ffmpeg}"
out="${1:-$root/docs/demo}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
for executable in "$python" "$encoder" node curl rsync; do
  command -v "$executable" >/dev/null || { echo "Missing recording dependency: $executable" >&2; exit 1; }
done
test -x "$root/frontend/node_modules/.bin/playwright" || { echo 'Run make setup first.' >&2; exit 1; }
work="$(mktemp -d)"
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  for pid in "${pids[@]}"; do wait "$pid" 2>/dev/null || true; done
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

read -r api_port web_port < <("$python" -c 'import socket; a,b=socket.socket(),socket.socket(); a.bind(("127.0.0.1",0)); b.bind(("127.0.0.1",0)); print(a.getsockname()[1],b.getsockname()[1])')
api="http://127.0.0.1:$api_port"
web="http://127.0.0.1:$web_port"
# Keep project dotenv files, the existing model registry and application data outside this run.
cd "$work"
export PYTHONPATH="$root/backend:$root" OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
unset OPSMIND_DEMO_PASSWORD
export OPSMIND_ENV=development OPSMIND_JWT_SECRET="$("$python" -c 'import secrets; print(secrets.token_urlsafe(48))')"
export OPSMIND_DATABASE_URL="sqlite+aiosqlite:///$work/demo.db" OPSMIND_MODEL_DIR="$work/models"
export OPSMIND_RUN_WORKERS_INPROCESS=true OPSMIND_ANALYSIS_SHARDS=1 OPSMIND_REDIS_URL=
export OPSMIND_EMBEDDING_BACKEND=hashing OPSMIND_LLM_PROVIDER=deterministic OPSMIND_ENABLE_RERANKER=false
export OPSMIND_QDRANT_URL= OPSMIND_QDRANT_PATH="$work/qdrant" OPSMIND_AGENT_ENROLLMENT_KEY=
export OPSMIND_LLM_HYBRID_ROUTING=false OPSMIND_LLM_API_KEY= OPSMIND_OTLP_TRACES_ENDPOINT= OPSMIND_NOTIFY_WEBHOOK_URL=
export OPSMIND_ACTIVE_DETECTOR=isolation_forest OPSMIND_RATE_LIMIT_PER_MINUTE=600
export OPSMIND_CORS_ORIGINS="[\"$web\"]" OPSMIND_DEMO_CREDENTIALS_FILE="$work/credentials.json"

mkdir "$work/frontend"
rsync -a --exclude node_modules --exclude '.next*' --exclude '.env*' --exclude '*.tsbuildinfo' \
  --exclude test-results --exclude playwright-report "$root/frontend/" "$work/frontend/"
ln -s "$root/frontend/node_modules" "$work/frontend/node_modules"
# The recorder runs next start. Skip standalone packaging of the symlinked dependencies.
node -e 'const fs = require("node:fs"); const p = process.argv[1]; fs.appendFileSync(p, "\nnextConfig.output = undefined;\n");' "$work/frontend/next.config.mjs"
(
  cd "$work/frontend"
  export BACKEND_URL="$api" NEXT_PUBLIC_WS_URL="" NEXT_TELEMETRY_DISABLED=1
  node node_modules/next/dist/bin/next build
) >"$work/build.log" 2>&1 & build_pid=$!; pids+=("$build_pid")

echo 'Training synthetic models and seeding the isolated stack.'
"$python" -m ml_engine.training.train --steps 4000 --model-dir "$work/models" --report-dir "$work/reports" >"$work/train.log" 2>&1 \
  || { tail -25 "$work/train.log" >&2; exit 1; }
"$python" "$root/scripts/seed.py"
"$python" -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port "$api_port" >"$work/api.log" 2>&1 & pids+=("$!")

wait "$build_pid" || { tail -40 "$work/build.log" >&2; exit 1; }
(
  cd "$work/frontend"
  exec node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port "$web_port"
) >"$work/web.log" 2>&1 & pids+=("$!")
wait_http() {
  for _ in {1..60}; do curl --max-time 2 -fsS "$1" >/dev/null && return; sleep 1; done
  echo "Timed out waiting for $1" >&2
  return 1
}
wait_http "$api/ready"
wait_http "$web/login"
# Read the generated key in-process. It never appears in simulator argv or shell output.
DEMO_API="$api" "$python" -u - <<'PY' >"$work/simulator.log" 2>&1 &
import json
import os
import sys
from pathlib import Path

from scripts.simulate import main

credentials = json.loads(Path(os.environ["OPSMIND_DEMO_CREDENTIALS_FILE"]).read_text())
sys.argv[1:] = ["--api", os.environ["DEMO_API"], "--enrollment-key", credentials["enrollment_key"],
                "--backfill", "10", "--speed", "3", "--duration", "150"]
main()
PY
pids+=("$!")
backfilled=0
for _ in {1..60}; do
  if awk '/backfilled/{found=1} END{exit !found}' "$work/simulator.log"; then backfilled=1; break; fi
  sleep 1
done
test "$backfilled" = 1 || { tail -30 "$work/simulator.log" >&2; exit 1; }

echo 'Recording the dashboard, synthetic incident and investigation.'
(
  cd "$root/frontend"
  CREDS_FILE="$work/credentials.json" E2E_BASE_URL="$web" DEMO_CAPTURE_DIR="$work" \
    node node_modules/@playwright/test/cli.js test --config playwright.screens.config.ts demo.capture.ts --workers=1
) || { tail -20 "$work/simulator.log" >&2; exit 1; }

"$encoder" -hide_banner -loglevel error -y -i "$work/dashboard.webm" -an \
  -vf 'scale=1920:1080:flags=lanczos,fps=30' -c:v libx264 -preset fast -crf 20 -pix_fmt yuv420p \
  -movflags +faststart "$work/opsmind-demo.mp4"
if [ -n "${OPSMIND_DEMO_SNAPSHOT:-}" ]; then
  "$python" "$root/scripts/export_demo_snapshot.py" "$work/demo.db" "$work/reports/ml_evaluation.json" "$OPSMIND_DEMO_SNAPSHOT"
fi
mv "$work/opsmind-demo.mp4" "$out/opsmind-demo.mp4"
mv "$work/opsmind-demo-thumbnail.png" "$out/opsmind-demo-thumbnail.png"
echo "Video and thumbnail exported to $out."
