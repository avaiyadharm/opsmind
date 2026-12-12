PY := .venv/bin/python
export PYTHONPATH := backend:.

.PHONY: setup setup-dl dev web seed simulate train eval-rag forecast test lint e2e load up down

setup:            ## Python venv + core deps + frontend deps
	python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd frontend && npm ci
setup-dl:         ## optional: torch + sentence-transformers (CPU)
	.venv/bin/pip install -r requirements-dl.txt
dev:              ## API on :8000 (SQLite, in-process workers)
	.venv/bin/uvicorn app.main:create_app --factory --reload --port 8000
web:              ## Next.js dev server on :3000
	cd frontend && npm run dev
seed:
	$(PY) scripts/seed.py
simulate:
	$(PY) scripts/simulate.py --backfill 15
train:
	$(PY) -m ml_engine.training.train
forecast:
	$(PY) -m ml_engine.forecasting
eval-rag:
	$(PY) -m rag_engine.evaluation.evaluate --rerank
test:
	$(PY) -m pytest -q -p no:logging --cov
lint:
	.venv/bin/ruff check .
e2e:              ## needs API + web running and seeded
	cd frontend && npx playwright test
load:             ## needs: pip install locust
	locust -f tests/performance/locustfile.py --host http://localhost:8000 --users 100 --spawn-rate 20 --run-time 2m --headless
up:
	docker compose up -d --build
down:
	docker compose down

# Aliases used in README
.PHONY: dev-backend dev-frontend typecheck test-cov test-e2e bench
dev-backend: dev
dev-frontend: web
typecheck:
	.venv/bin/mypy
test-cov:
	$(PY) -m pytest -q -p no:logging --cov --cov-report=term
test-e2e: e2e
bench:            ## SQLite dev-stack benchmark → reports/benchmarks.{json,md}
	$(PY) scripts/benchmark.py

.PHONY: demo-record
demo-record:
	bash scripts/record_showcase.sh
