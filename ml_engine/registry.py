"""File-based model registry (versioning, activation, rollback).

registry.json is the source of truth on disk; the backend mirrors entries into the
``ml_models`` table for the UI. Only artifacts inside ``model_dir`` are loadable.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ml_engine.anomaly_detection import AnomalyDetectionStrategy


@dataclass
class ModelEntry:
    model_name: str
    model_version: str
    algorithm: str
    artifact_location: str
    training_metadata: dict[str, Any] = field(default_factory=dict)
    evaluation_metrics: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    is_active: bool = False


class ModelRegistry:
    def __init__(self, model_dir: str | Path) -> None:
        self.root = Path(model_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.file = self.root / "registry.json"
        self._lock = threading.Lock()

    def _read(self) -> list[ModelEntry]:
        if not self.file.exists():
            return []
        return [ModelEntry(**e) for e in json.loads(self.file.read_text())]

    def _write(self, entries: list[ModelEntry]) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(e) for e in entries], indent=2, default=str))
        tmp.replace(self.file)  # atomic rename

    def list(self) -> list[ModelEntry]:
        with self._lock:
            return self._read()

    def register(self, strategy: AnomalyDetectionStrategy, metrics: dict[str, Any], meta: dict[str, Any],
                 activate: bool = False) -> ModelEntry:
        with self._lock:
            entries = self._read()
            version = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
            existing = {e.model_version for e in entries if e.model_name == strategy.name}
            while version in existing:
                version += "b"
            rel = Path(strategy.name) / f"{version}.joblib"
            strategy.save(self.root / rel)
            entry = ModelEntry(strategy.name, version, strategy.algorithm, str(rel), meta, metrics)
            entries.append(entry)
            self._write(entries)
        if activate:
            self.activate(strategy.name, version)
            entry.is_active = True
        return entry

    def activate(self, name: str, version: str) -> None:
        """Exactly one active version per model name. Rollback == activate older version."""
        with self._lock:
            entries = self._read()
            if not any(e.model_name == name and e.model_version == version for e in entries):
                raise KeyError(f"{name}:{version} not found")
            for e in entries:
                if e.model_name == name:
                    e.is_active = e.model_version == version
            self._write(entries)

    def active(self, name: str) -> ModelEntry | None:
        return next((e for e in self.list() if e.model_name == name and e.is_active), None)

    def load(self, entry: ModelEntry) -> AnomalyDetectionStrategy:
        return AnomalyDetectionStrategy.load(self.root / entry.artifact_location, self.root)
