# Demonstration refresh verification

## Application and scope

- Recording date was December 12, 2026. The application source was `65712965fe984cbd82c2205953540ebcfed10550` on `main`. The local Docker backend's assistant source matched the checkout by SHA-256.
- The previous README led with an 87-second V4 recording using the deterministic assistant and a mixture of screenshot generations. The refreshed README replaces that showcase with captures from one current Docker stack and distinguishes the local walkthrough from the earlier public replay.
- The recording used an isolated Compose project, loopback-bound browser and API ports, and separate PostgreSQL, Redis, Qdrant and model volumes. Existing credentials and data were outside the recording stack. The logo assets were unchanged.

## Pipeline verification

- Frontend, API, PostgreSQL, Redis, Qdrant, ML worker and AI worker reported healthy in Compose. PostgreSQL reported Alembic revision `0009`. API readiness confirmed database, queue, detector and Ollama connectivity. Qdrant readiness is lazy. The knowledge search checked the indexed collection at use time.
- PostgreSQL contained 1,374 metric rows and 15 knowledge documents at one run-time check. Playwright authenticated before rendering the recorded context. The recording asserted a four-host synthetic inventory and observed four telemetry WebSocket messages before the first showcase screenshot. The simulator injected the scenario through the normal ingest API. The final check counted 3,167 metric rows across repeated capture attempts. The temporary stack was stopped with its volumes retained.
- The browser opened the CPU incident generated for `web-01` and checked its observed-facts panel. The video labels incident diagnosis as rules-based and shows hypotheses as advisory.
- The existing [public replay](https://opsmind-v4-demo.pages.dev/) returned HTTP 200 in a fresh Chromium session. The playback cursor advanced, reset worked, and the host selector switched. The browser made only static GET requests during verification, without contacting a backend.
- The README keeps the existing CI badge and architecture and evaluation sections. GitHub returned the CI workflow badge with a passing status. The local walkthrough and the public replay have separate descriptions.

## Deliverables and release status

- The local MP4 in `docs/demo/opsmind-demo.mp4` runs about 2 minutes and 24 seconds. It uses H.264 at 1920 × 1080 and 30 fps, with the playback index at the beginning of the file. FFmpeg decoded the full video and playback started successfully in a fresh Chrome session.
- The dashboard thumbnail and five-second GIF are in `docs/demo/`. The sixteen screenshots in `docs/screenshots/latest/` include desktop, light-theme and mobile views. The README filesystem links and logo asset paths were verified.
- The successful Playwright walkthrough verified two replies attributed to `ollama:qwen2.5:1.5b`. The CPU ranking used the scoped fleet tool and displayed citation `[M1]`. Three focused fallback and circuit-breaker tests passed. ESLint and TypeScript checks also passed.
- The full MP4 is local and excluded from Git. The README links to the new GIF preview and the verified public static replay. Full-video hosting and a public full-stack deployment remain pending.

## Reproduction

Run `make demo-record` against the synthetic stack prepared in the [recording guide](../docs/demo/RECORDING_GUIDE.md). The guide documents private credentials and loopback bindings. Capture uses Playwright Chromium for the current application and FFmpeg for the MP4, dashboard thumbnail and GIF. See the [scenario](../docs/demo/DEMO_SCENARIO.md) and [caption transcript](../docs/demo/TRANSCRIPT.md).
