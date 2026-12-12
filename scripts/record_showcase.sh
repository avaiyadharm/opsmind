#!/usr/bin/env bash
# Capture a prepared localhost-only showcase deployment with synthetic data.
set -euo pipefail
umask 077
root="$(cd "$(dirname "$0")/.." && pwd)"
python="${OPSMIND_DEMO_PYTHON:-$root/.venv/bin/python}"
encoder="${FFMPEG:-ffmpeg}"
out="${1:-$root/docs/demo}"
screens="${2:-$root/docs/screenshots/latest}"
api_port="${OPSMIND_SHOWCASE_API_PORT:-18000}"
web_port="${OPSMIND_SHOWCASE_WEB_PORT:-13000}"
if [[ ! "$api_port" =~ ^[0-9]{1,5}$ || ! "$web_port" =~ ^[0-9]{1,5}$ ]]; then
  echo "Showcase ports must be numeric localhost ports." >&2
  exit 1
fi
api="http://localhost:$api_port"
web="http://localhost:$web_port"
: "${CREDS_FILE:?Set CREDS_FILE to the private credentials from the isolated showcase stack}"
credentials="$(cd "$(dirname "$CREDS_FILE")" && pwd)/$(basename "$CREDS_FILE")"
for executable in "$python" "$encoder" node curl; do
  command -v "$executable" >/dev/null || { echo "Missing dependency: $executable" >&2; exit 1; }
done
curl --max-time 5 -fsS "$api/ready" >/dev/null
curl --max-time 5 -fsS "$web/login" >/dev/null
work="$(mktemp -d)"
simulator=""
cleanup() {
  if [[ -n "$simulator" ]]; then
    kill "$simulator" 2>/dev/null || true
    wait "$simulator" 2>/dev/null || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$work/screenshots"
cd "$root"
CREDS_FILE="$credentials" SHOWCASE_API="$api" "$python" -u - <<'PY' >"$work/simulator.log" 2>&1 &
import json
import os
import sys
from pathlib import Path

import httpx

from scripts.simulate import main

credentials = json.loads(Path(os.environ["CREDS_FILE"]).read_text())
api = os.environ["SHOWCASE_API"]
with httpx.Client(base_url=f"{api}/api/v1", timeout=8) as client:
    login = client.post("/auth/login", json={"email": "admin@opsmind.local",
                                           "password": credentials["admin_password"]})
    login.raise_for_status()
    response = client.get("/servers", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    response.raise_for_status()
    inventory = response.json()
    if inventory["total"] != 4 or not all(host["is_simulated"] for host in inventory["items"]):
        raise SystemExit("Expected a four-host synthetic inventory. No telemetry was sent.")
sys.argv[1:] = ["--api", api, "--enrollment-key", credentials["enrollment_key"],
                "--backfill", "10", "--speed", "3", "--duration", "310"]
main()
PY
simulator=$!
for _ in {1..45}; do
  if awk '/backfilled/{found=1} END{exit !found}' "$work/simulator.log"; then break; fi
  if ! kill -0 "$simulator" 2>/dev/null; then echo "Synthetic telemetry failed to start." >&2; exit 1; fi
  sleep 1
done
awk '/backfilled/{found=1} END{exit !found}' "$work/simulator.log" || { echo "No synthetic backfill received." >&2; exit 1; }
(
  cd frontend
  CREDS_FILE="$credentials" E2E_BASE_URL="$web" DEMO_CAPTURE_DIR="$work" \
    node node_modules/@playwright/test/cli.js test --config playwright.screens.config.ts showcase.capture.ts --workers=1
)
"$encoder" -hide_banner -loglevel error -y -i "$work/dashboard.webm" -an \
  -vf 'scale=1920:1080:flags=lanczos,fps=30' -c:v libx264 -preset fast -crf 20 -pix_fmt yuv420p \
  -movflags +faststart "$work/opsmind-demo.mp4"
"$encoder" -hide_banner -loglevel error -y -i "$work/screenshots/01-overview-dark.png" -frames:v 1 \
  -vf 'drawbox=x=iw/2-47:y=ih/2-34:w=94:h=68:color=black@0.84:t=fill,drawbox=x=iw/2-47:y=ih/2-34:w=94:h=68:color=white@0.85:t=2,geq=lum=if(between(X\,W/2-9\,W/2+15)*lte(abs(Y-H/2)\,(W/2+15-X)*0.58)\,235\,lum(X\,Y)):cb=cb(X\,Y):cr=cr(X\,Y)' \
  "$work/opsmind-demo-thumbnail.png"
"$encoder" -hide_banner -loglevel error -y -ss 10 -t 5 -i "$work/opsmind-demo.mp4" \
  -filter_complex 'fps=6,scale=640:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=80[p];[b][p]paletteuse=dither=bayer' \
  -loop 0 "$work/opsmind-demo-preview.gif"
mkdir -p "$out" "$screens"
cp "$work"/screenshots/*.png "$screens/"
cp "$work"/opsmind-demo* "$out/"
echo "Exported the walkthrough, thumbnail and preview to $out."
