from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORM


class IncidentOut(ORM):
    id: str
    server_id: str | None
    title: str
    description: str
    severity: str
    status: str
    anomaly_score: float | None
    affected_metrics: list
    occurrence_count: int
    detected_at: datetime
    last_seen_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    resolution_notes: str | None
    assigned_user_id: str | None
    is_simulated: bool
    hostname: str | None = None


class EvidenceOut(ORM):
    id: str
    evidence_type: str
    evidence_reference: str
    timestamp: datetime
    details: dict[str, Any]


class TimelineOut(ORM):
    id: str
    kind: str
    message: str
    user_id: str | None
    timestamp: datetime
    data: dict[str, Any]


class DiagnosisOut(ORM):
    id: str
    summary: str
    potential_root_causes: list
    evidence: list
    recommendations: list
    uncertainty: str
    report: dict[str, Any]
    trace: list
    model_name: str
    created_at: datetime


class IncidentDetailOut(IncidentOut):
    evidence: list[EvidenceOut] = []
    diagnoses: list[DiagnosisOut] = []
    related: list[IncidentOut] = []


class AckIn(BaseModel):
    note: str | None = Field(None, max_length=2000)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(open|acknowledged|investigating|resolved)$")
    note: str | None = Field(None, max_length=2000)


class AssignIn(BaseModel):
    user_id: str | None


class ResolveIn(BaseModel):
    resolution_notes: str = Field(min_length=3, max_length=10_000)
    add_to_knowledge_base: bool = True


class AlertRuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    metric: str = Field(pattern="^(cpu_usage|memory_usage|disk_usage|load_average|network_sent|network_received|process_count)$")
    condition: str = Field(pattern="^(>|>=|<|<=)$")
    threshold: float
    duration_seconds: int = Field(0, ge=0, le=86_400)
    severity: str = Field("medium", pattern="^(info|low|medium|high|critical)$")
    enabled: bool = True


class AlertRuleOut(AlertRuleIn, ORM):
    id: str
    created_at: datetime
