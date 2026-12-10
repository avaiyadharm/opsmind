# Contributing

1. `make setup` (Python venv + frontend deps), then `make dev` / `make web`.
2. Before opening a PR: `make lint test` (ruff + pytest) and `cd frontend && npm run lint && npm run typecheck && npm run build`.
3. Keep ML/RAG numbers honest: regenerate reports with `make train eval-rag`; never hand-edit `reports/`.
4. New collectors: subclass `agent.collectors.base.Collector`, decorate with `@register`, add a unit test.
5. New detector: subclass `AnomalyDetectionStrategy`, add to `STRATEGIES`, it is picked up by training/evaluation.
6. Never commit `.env`, `.demo-credentials`, model artifacts or databases.
