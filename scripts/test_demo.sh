#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
test -s infrastructure/demo/snapshot.json
port="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
python3 -u -m http.server "$port" --bind 127.0.0.1 --directory infrastructure/demo >/dev/null 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
export REPLAY_BASE_URL="http://127.0.0.1:$port"
for _ in {1..20}; do curl -fsS "$REPLAY_BASE_URL/" >/dev/null 2>&1 && break; sleep 0.25; done
cd frontend
node node_modules/@playwright/test/cli.js test e2e/demo.spec.ts --workers=1
