# Recording guide

Install the repository dependencies and Playwright Chromium with `make setup` and `(cd frontend && npx playwright install chromium)`. Make FFmpeg with H.264 encoding available on your PATH, or set `FFMPEG` to its executable path.

From the repository root:

```bash
OPSMIND_DEMO_SNAPSHOT="$PWD/infrastructure/demo/snapshot.json" bash scripts/record_demo.sh
bash scripts/test_demo.sh
```

The recorder uses random loopback ports and a temporary frontend build, database, vector store, model registry, and credential file. It trains on synthetic data, runs the existing simulator, and records Chromium after authentication in a separate unrecorded context. The script deletes temporary services and data on exit. An optional first argument selects the MP4 and thumbnail output directory. The source MP4 is ignored by Git. Review the exported content before publishing or replacing a release asset.

The capture is silent with burned-in captions. Supply the [transcript](TRANSCRIPT.md) alongside the video. To regenerate the older screenshot gallery separately, run `SCREENSHOTS_DIR="$PWD/docs/screenshots/v4" bash scripts/ci_e2e.sh` against the existing isolated test harness.
