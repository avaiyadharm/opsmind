"""Evidence bundle passed from the backend to the AI engine (plain data, no DB access)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class IncidentContext:
    incident_id: str
    title: str
    severity: str
    detected_at: str
    hostname: str
    anomaly_score: float | None
    affected_metrics: list[dict[str, Any]]  # [{"metric": "cpu", "deviation": 7.1}]
    metric_summary: dict[str, dict[str, float]]  # metric -> {"baseline": x, "current": y, "peak": z}
    processes: list[dict[str, Any]] = field(default_factory=list)
    log_signatures: list[dict[str, Any]] = field(default_factory=list)  # {signature, severity, count, sample}
    impacted_services: list[str] = field(default_factory=list)
    upstream_services: list[str] = field(default_factory=list)
    similar_incidents: list[dict[str, Any]] = field(default_factory=list)
    is_simulated: bool = False
