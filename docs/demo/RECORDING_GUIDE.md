# Record the OpsMind walkthrough

The full H.264 walkthrough is exported to `docs/demo/opsmind-demo.mp4`, which Git ignores. The thumbnail, animated preview, and caption transcript can be browsed from the repository. The public interactive replay is a separate static site.

## Prepare a dedicated stack

Install Docker Compose with support for `!override`, Node.js, the project Python dependencies, Playwright Chromium, and FFmpeg with libx264. Use a fresh Compose project and an independent environment file containing random URL-safe values for `POSTGRES_PASSWORD` and `OPSMIND_JWT_SECRET`. Keep that file and generated demo credentials outside Git. The recording override binds the API and frontend to loopback. PostgreSQL, Redis, Qdrant, workers, and Ollama stay on the Compose network.

From the repository root, set `SHOWCASE_ENV` to the private environment file and run the following in Bash. Configure the Ollama model explicitly if you already have a different local model cache. The example pulls Qwen 2.5 1.5B into the isolated cache if needed.

```bash
umask 077
capture_dir="$(mktemp -d)"
compose=(docker compose --env-file "$SHOWCASE_ENV" -p opsmind-showcase
  -f docker-compose.yml -f infrastructure/docker/showcase.compose.yml --profile llm)
"${compose[@]}" up -d --build --wait --wait-timeout 180
"${compose[@]}" exec -T ollama ollama pull qwen2.5:1.5b
"${compose[@]}" exec -T -e OPSMIND_DEMO_CREDENTIALS_FILE=/tmp/showcase-creds.json backend python scripts/seed.py
"${compose[@]}" exec -T backend cat /tmp/showcase-creds.json >"$capture_dir/credentials.json"
CREDS_FILE="$capture_dir/credentials.json" make demo-record
"${compose[@]}" down
rm "$capture_dir/credentials.json"
rmdir "$capture_dir"
```

The simulator runs only during capture. The recorder checks health, authenticates before recording, requires a four-host synthetic inventory, waits for live WebSocket events, and captures real application interactions. It exports the MP4, dashboard thumbnail, five-second GIF, and screenshots in `docs/screenshots/latest/`. Set `FFMPEG` to an explicit encoder path when FFmpeg is outside your shell path. A failed check stops the export so existing assets remain available.

Use a fresh project name for a new recording if the earlier synthetic incidents would make the sequence ambiguous. `down` retains volumes. The separate [replay deployment guide](DEPLOYMENT.md) covers publishing recorded synthetic data without a backend.
