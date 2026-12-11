# V4 source audit

Baseline revision `ff980c3c6a68f2268ce10b1a0e6e3de0696d389d`. Hosted CI run 3 passed for this revision.

| Area | Source and finding | Validation |
| --- | --- | --- |
| OS and agent | `agent/collectors/process.py` fully sorts process rows twice for small top-k lists. Offline storage in `agent/buffering/sqlite_buffer.py` uses separate SQLite autocommit writes for insert and pruning. | Compare selection results including ties. Agent CPU and offline crash tests remain separate. |
| OOP and DSA | `app.workers.runner.WorkerPool` already owns retries and dispatch. `app.workers.outbox` already separates database intent publication from receipt. | Extend these boundaries and test broker outages and replay. |
| Backend, DBMS and distributed delivery | Incident and knowledge updates commit before direct broker enqueue. Redis retry cannot cover a job that never reaches the broker. | Persist AI intents in the same transaction. Exercise worker completion, delivery replay and PostgreSQL locking. |
| ML and deep learning | `ml_engine/evaluation/public_series.py` supports a temporal V3 ablation. Small reused NAB series do not establish generalization. | Preserve historic artifacts and expand independent positive and negative windows before promotion. |
| Retrieval | `rag_engine/evaluation/evaluate.py` previously loaded one fixed label file and used names that could collide across directories. | Allow separate label manifests, validate referenced IDs and retain the baseline defaults. |
| Generative and agentic AI | `ai_engine/evaluation/evaluate_diagnosis.py` reports combined top-1 accuracy across model and fallback. | Reclassify stored cases by actual report source and report counts alongside scores. |
| Frontend, network and observability | Existing browser checks cover the live dashboard socket. The frontend has previous analytics and health screens. | Capture V4 browser and trace results. Profile rendering and network latency separately. |
| DevOps and security | V3 pinned the browser runner and patched PostCSS. V3 Python audit identified unresolved upload, auth and routing advisories. | Check new upload pins and schema migration. Hosted V4 and Kubernetes remain separate gates. |
