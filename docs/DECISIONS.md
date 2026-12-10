# Architecture decision log

1. **Modular monolith + workers, not microservices.** One deployable API keeps transactions simple (incident +
   evidence + timeline); CPU-heavy work is isolated by process, not by network service.
2. **FastAPI** — async I/O for many concurrent agents/WebSockets, Pydantic validation, OpenAPI for free.
3. **PostgreSQL + Redis + Qdrant** — each does one job: durable relational truth / ephemeral coordination /
   approximate nearest-neighbour search with payload filtering.
4. **SQLite + embedded Qdrant + in-process queue for development** — the whole platform runs on a laptop with
   `pip install` only; the same interfaces back the production services.
5. **Isolation Forest as online default** — unsupervised, fast, no labelled data; better-scoring
   semi-supervised models are available when labelled normal data exists.
6. **Threshold tuning under an FPR cap** — alert fatigue is the real cost in operations.
7. **Debounce (2 consecutive anomalies) + require an explainable contributor (robust z ≥ 3)** before opening an
   incident; unexplained blips only mark the metric.
8. **Deterministic diagnoser as a first-class provider** — CI needs no paid APIs; production degrades gracefully.
9. **Custom bounded workflow instead of LangGraph** — seven nodes with explicit dependencies, timeouts, one
   bounded retry loop and a trace; no extra dependency or hidden control flow.
10. **Chunk text in PostgreSQL** — BM25 and citations work even when the vector DB is down; Qdrant is rebuildable.
11. **Access token in memory, refresh token httpOnly cookie behind a same-origin Next.js proxy** — limits XSS
    token theft and avoids cross-site cookies.
12. **NumPy fast path for online features, verified against the pandas pipeline** — 26 ms → 5 ms per sample
    without risking train/serve skew.
13. **LSTM not used in production** — it lost to persistence in evaluation.
14. **`datasets/` renamed to `data/`** — a top-level `datasets` package shadows HuggingFace `datasets`,
    breaking sentence-transformers imports.
15. **Scale-free features** (z-scores, rates of change, percentages) instead of absolute process counts, byte
    rates and load — absolute magnitudes differ by host and caused cross-host false alarms on real telemetry.
16. **Per-host baselining** after a 30-minute warm-up: a server's threshold is the higher of the fleet threshold
    and its own 99.5th-percentile score. Sustained anomalies are held out of the baseline; isolated flags are
    kept (excluding them made the threshold drift down — caught by a unit test).
17. **`disk_z` feature** added after the diagnosis evaluation showed gradual disk fills were detected late or
    missed (3/5 → 5/5 detected).
18. **Named, sharded queues** (`analyze:<shard>`, `ai`) so ML workers scale horizontally without sharing
    per-server state, and workers stop popping tasks they cannot handle.
19. **Run the backend suite on PostgreSQL in CI** — SQLite ignores `VARCHAR` lengths and hid a real bug.

20. **A trend detector beside the point-anomaly model** for slow memory/disk growth: OLS slope over a
    3-minute window, firing only on a steady (R² ≥ 0.8), large (≥ 3 pts) and host-unusual climb. The window
    was chosen by `ml_engine.evaluation.trend_sweep` (fastest with zero trend alarms on synthetic and real data).
21. **Ollama thread count = container CPU limit.** Ollama defaults to the host's logical cores; inside a
    6-CPU container that oversubscribed and ran 5–10× slower (1.7–3.5 vs 17.4 tokens/s measured).
22. **Repair, don't discard, near-valid LLM JSON.** Small models return `""` for a list or a string for an
    evidence list; one slip used to throw away the whole answer. Type-only repairs (never adding content,
    never upgrading confidence) run before Pydantic validation and are written to the workflow trace.
23. **pg_trgm GIN indexes for log search** (migration 0003, PostgreSQL only): `ILIKE '%term%'` cannot use a
    B-tree, so search was a full scan.
