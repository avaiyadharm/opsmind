# Object-oriented design and patterns

| Pattern | Where | Why it helps |
|---|---|---|
| **Strategy** | `ml_engine/anomaly_detection.py` — `AnomalyDetectionStrategy` → `ZScoreStrategy`, `IsolationForestStrategy`, `OneClassSVMStrategy`, `AutoencoderStrategy` | Training, calibration, evaluation and the online detector depend only on `fit/score/calibrate/predict/explain`; algorithms are swappable by config |
| **Factory** | `CollectorFactory` (agent), `create_strategy`, `create_provider`, `create_embedder` | Construction from configuration in one place; new collectors self-register with a decorator (open/closed) |
| **Adapter** | `ai_engine/providers/*` | Ollama, OpenAI-compatible and Anthropic HTTP APIs behind one `LLMProvider.complete()` |
| **Decorator / Proxy** | `GuardedProvider` | Adds a circuit breaker to any provider without changing it |
| **Circuit Breaker** | `ai_engine/providers/base.py` | closed → open → half-open; fail fast to the deterministic fallback |
| **Observer** | `backend/app/services/events.py` `EventBus` | Ingestion/incident engine publish events; WebSocket broadcaster and Redis bridge subscribe; a failing subscriber is isolated |
| **Repository / scoped queries** | `org_server`, `incident_service.get_scoped`, knowledge `_doc` | Data access always tenant-scoped; services don't hand-write ownership checks |
| **Dependency Injection** | `core/container.py` + FastAPI `Depends` | Composition root builds queue, detector, RAG, provider once; tests pass fakes (`start_workers=False`, in-memory Qdrant, scripted LLM) |
| **Template Method** | `AnomalyDetectionStrategy.fit` wraps `_fit` (scaling, timing) | Shared pre/post-processing, subclass-specific core |
| **State machine** | `ai_engine/agents/workflow.py`, incident `TRANSITIONS` | Explicit allowed transitions; invalid ones → 409 |

Principles: each collector/service has one responsibility (SRP); interfaces are small (`Collector.collect`,
`TaskQueue`, `Embedder.embed`) (ISP); high-level policy depends on abstractions (DIP). Patterns were only used where
they removed a real coupling — e.g. there is no repository class hierarchy because SQLAlchemy already is one.
