#!/bin/sh
set -e
case "$1" in
  api)
    python -m app.database.migrate
    # train a model on first start if none exists (reproducible synthetic data, ~10 s CPU)
    [ -f artifacts/models/registry.json ] || python -m ml_engine.training.train --steps 8000 || echo "training skipped"
    exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers --timeout-keep-alive 30 --workers "${API_WORKERS:-2}" ;;
  worker)
    shift; exec python -m app.workers.main "$@" ;;
  seed)
    exec python scripts/seed.py ;;
  *) exec "$@" ;;
esac
