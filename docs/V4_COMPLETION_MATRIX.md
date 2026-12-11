# V4 completion matrix

| Domain | Priority | Status | Baseline and change | Gate or limitation |
| --- | --- | --- | --- | --- |
| OS telemetry and DSA | Medium | Verified | Top-k CPU and memory selection uses heaps in the process collector. Same results on the seeded selection replay. Fault injection verifies atomic SQLite insertion and pruning. | End-to-end overhead, cgroups, adaptive collection and offline recovery remain pending. |
| OOP, backend and database | High | Verified | Reuses existing composition root, worker lifecycle and transactional outbox pattern. Adds migration 0009. | A bounded PostgreSQL burst was measured. Stable profiling, query plans, partitioning, capacity and recovery exercises remain pending. |
| Distributed systems | High | Verified | Diagnosis and indexing survive broker publication gaps. Index add/rebuild retries target a single document. | Tenant-scoped administrative replay uses a fresh delivery identity. Cross-store reconciliation and shard reassignment remain pending. |
| ML and model operations | High | Verified | Compared both detectors, causal features and normal-only calibration on identical chronological splits in the reused pilot. | Independent dataset expansion, causal model comparisons, drift, promotion and real host benchmarks remain pending. |
| Deep learning | Medium | Rejected after evaluation | Autoencoder and LSTM were evaluated on bounded synthetic test splits. | Neither was promoted. Independent comparisons and broader checkpoint experiments remain pending. |
| RAG | High | Implemented | External label manifests and candidate budgets added. Compared cached MiniLM with and without reranking on the bundled queries. | Independent judgements, embedding comparisons and expansion remain pending. |
| Generative and agentic AI | High | Implemented | Historical diagnosis reports separated by actual output source. | Live and independent diagnosis, semantic verification and latency trials remain pending. |
| Frontend, networking and observability | Medium | Verified | Organization queue workspace displays durable AI status and admin retries. | Seven Chromium scenarios passed. Broader UX and network profiling remain pending. |
| Security and quality | High | Verified | Upload parser, PDF library and JWT library upgraded. Removed unused orjson. | The audit reported eight remaining advisories across Starlette and pytest. CI rejects new findings and expires the documented exceptions on 2027-01-11. |
| DevOps | High | Pending | Hosted V3 passed. | V4 branch push is authorized. GitHub CI verified full V4 Compose startup. Kubernetes rendered locally, with live-cluster verification pending. |
| Real telemetry and deployment | Medium | Blocked | Existing approved public data retained. | Additional private collection, new large downloads and hosted deployment require explicit authorization. |
