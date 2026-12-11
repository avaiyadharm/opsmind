from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, IdMixin, JSONType, TimestampMixin, UTCDateTime, utcnow

__all__ = ["AIOutbox", "User", "Organization", "Membership", "RefreshToken", "Server", "Agent", "Metric", "ProcessSnapshot",
           "LogEntry", "Incident", "IncidentEvidence", "IncidentEvent", "AIDiagnosis", "KnowledgeDocument",
           "KnowledgeChunk", "MLModel", "AlertRule", "AuditLog", "ServiceNode", "ServiceDependency", "TaskRecord", "AnalysisOutbox", "DetectorCheckpoint",
           "ROLES", "INCIDENT_STATUSES", "SEVERITIES"]

ROLES = ("admin", "operator", "viewer")
INCIDENT_STATUSES = ("open", "acknowledged", "investigating", "resolved")
SEVERITIES = ("info", "low", "medium", "high", "critical")


class Organization(IdMixin, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(200), unique=True)
    settings: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="viewer")  # default role in their primary org
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    memberships: Mapped[list[Membership]] = relationship(back_populates="user", lazy="selectin")


class Membership(Base):
    __tablename__ = "organization_memberships"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="viewer")
    user: Mapped[User] = relationship(back_populates="memberships")
    __table_args__ = (CheckConstraint("role in ('admin','operator','viewer')", name="role_valid"),)


class RefreshToken(IdMixin, Base):
    """Opaque refresh tokens (hashed). Rotation: each use revokes the token and issues a
    new one in the same ``family``; re-use of a revoked token revokes the whole family."""
    __tablename__ = "refresh_tokens"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    family: Mapped[str] = mapped_column(String(32), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Server(IdMixin, Base):
    __tablename__ = "servers"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    hostname: Mapped[str] = mapped_column(String(255))
    machine_id: Mapped[str] = mapped_column(String(64))
    operating_system: Mapped[str | None] = mapped_column(String(100))
    kernel_version: Mapped[str | None] = mapped_column(String(200))
    architecture: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="online")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    importance: Mapped[int] = mapped_column(Integer, default=1)  # 1..3 business criticality
    tags: Mapped[dict] = mapped_column(JSONType, default=dict)
    registered_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_seen: Mapped[datetime | None] = mapped_column(UTCDateTime())
    latest: Mapped[dict] = mapped_column(JSONType, default=dict)  # denormalised latest summary for fast lists
    __table_args__ = (UniqueConstraint("organization_id", "machine_id", name="uq_server_org_machine"),)


class Agent(IdMixin, Base):
    __tablename__ = "agents"
    server_id: Mapped[str] = mapped_column(ForeignKey("servers.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    version: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | revoked
    configuration: Mapped[dict] = mapped_column(JSONType, default=dict)
    last_heartbeat: Mapped[datetime | None] = mapped_column(UTCDateTime())
    heartbeat_info: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Metric(Base):
    __tablename__ = "metrics"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    server_id: Mapped[str] = mapped_column(ForeignKey("servers.id", ondelete="CASCADE"))
    event_id: Mapped[str] = mapped_column(String(64))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime())
    cpu_usage: Mapped[float | None] = mapped_column(Float)
    memory_usage: Mapped[float | None] = mapped_column(Float)
    disk_usage: Mapped[float | None] = mapped_column(Float)
    network_sent: Mapped[float | None] = mapped_column(Float)  # bytes/s
    network_received: Mapped[float | None] = mapped_column(Float)  # bytes/s
    load_average: Mapped[float | None] = mapped_column(Float)
    process_count: Mapped[int | None] = mapped_column(Integer)
    anomaly_score: Mapped[float | None] = mapped_column(Float)
    is_anomaly: Mapped[bool | None] = mapped_column(Boolean)
    additional_metrics: Mapped[dict] = mapped_column(JSONType, default=dict)
    __table_args__ = (
        UniqueConstraint("server_id", "event_id", name="uq_metrics_server_event"),  # idempotent ingestion
        Index("ix_metrics_server_ts", "server_id", "timestamp"),  # dominant access path
    )


class ProcessSnapshot(Base):
    __tablename__ = "process_snapshots"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    server_id: Mapped[str] = mapped_column(ForeignKey("servers.id", ondelete="CASCADE"))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime())
    pid: Mapped[int] = mapped_column(Integer)
    parent_pid: Mapped[int | None] = mapped_column(Integer)
    process_name: Mapped[str] = mapped_column(String(128))
    cpu_usage: Mapped[float | None] = mapped_column(Float)
    memory_usage: Mapped[float | None] = mapped_column(Float)
    thread_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(String(32))
    running_seconds: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (Index("ix_proc_server_ts", "server_id", "timestamp"),)


class LogEntry(Base):
    __tablename__ = "logs"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    server_id: Mapped[str] = mapped_column(ForeignKey("servers.id", ondelete="CASCADE"))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime())
    severity: Mapped[str] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    event_signature: Mapped[str] = mapped_column(String(16))
    occurrences: Mapped[int] = mapped_column(Integer, default=1)  # duplicate collapse counter
    meta: Mapped[dict] = mapped_column("metadata", JSONType, default=dict)
    __table_args__ = (
        Index("ix_logs_server_ts", "server_id", "timestamp"),
        Index("ix_logs_signature", "event_signature"),
        Index("ix_logs_severity_ts", "severity", "timestamp"),
    )


class Incident(IdMixin, Base):
    __tablename__ = "incidents"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    server_id: Mapped[str | None] = mapped_column(ForeignKey("servers.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(10), default="low")
    status: Mapped[str] = mapped_column(String(20), default="open")
    anomaly_score: Mapped[float | None] = mapped_column(Float)
    fingerprint: Mapped[str] = mapped_column(String(64))  # dedup/grouping key
    affected_metrics: Mapped[list] = mapped_column(JSONType, default=list)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    assigned_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        Index("ix_incidents_org_status_detected", "organization_id", "status", "detected_at"),
        Index("ix_incidents_fingerprint", "fingerprint"),
        CheckConstraint("status in ('open','acknowledged','investigating','resolved')", name="status_valid"),
        CheckConstraint("severity in ('info','low','medium','high','critical')", name="severity_valid"),
    )


class IncidentEvidence(IdMixin, Base):
    __tablename__ = "incident_evidence"
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    evidence_type: Mapped[str] = mapped_column(String(30))  # metric | log | process | document | dependency
    evidence_reference: Mapped[str] = mapped_column(String(200))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    details: Mapped[dict] = mapped_column(JSONType, default=dict)


class IncidentEvent(IdMixin, Base):
    """Timeline entries (state transitions, notes, re-occurrences)."""
    __tablename__ = "incident_events"
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    message: Mapped[str] = mapped_column(Text)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    data: Mapped[dict] = mapped_column(JSONType, default=dict)


class AIDiagnosis(IdMixin, Base):
    __tablename__ = "ai_diagnoses"
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    summary: Mapped[str] = mapped_column(Text)
    potential_root_causes: Mapped[list] = mapped_column(JSONType, default=list)
    evidence: Mapped[list] = mapped_column(JSONType, default=list)
    recommendations: Mapped[list] = mapped_column(JSONType, default=list)
    uncertainty: Mapped[str] = mapped_column(Text, default="")
    report: Mapped[dict] = mapped_column(JSONType, default=dict)  # full validated structured report
    trace: Mapped[list] = mapped_column(JSONType, default=list)  # agentic workflow trace
    model_name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class KnowledgeDocument(IdMixin, Base):
    __tablename__ = "knowledge_documents"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(300))
    document_type: Mapped[str] = mapped_column(String(30))  # runbook | documentation | incident_report | ...
    mime_type: Mapped[str] = mapped_column(String(50))
    content_hash: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    processing_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|processing|indexed|failed
    error: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict] = mapped_column("metadata", JSONType, default=dict)
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    __table_args__ = (UniqueConstraint("organization_id", "content_hash", name="uq_doc_org_hash"),)


class KnowledgeChunk(IdMixin, Base):
    """Chunk text kept relationally as the source of truth for BM25 and citations;
    Qdrant holds the vectors (same id)."""
    __tablename__ = "knowledge_chunks"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # "<document_id>-<ordinal>"
    document_id: Mapped[str] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(String(300), default="")
    page: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)


class MLModel(IdMixin, Base):
    __tablename__ = "ml_models"
    model_name: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(50))
    algorithm: Mapped[str] = mapped_column(String(50))
    training_metadata: Mapped[dict] = mapped_column(JSONType, default=dict)
    evaluation_metrics: Mapped[dict] = mapped_column(JSONType, default=dict)
    artifact_location: Mapped[str] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    __table_args__ = (UniqueConstraint("model_name", "model_version", name="uq_model_name_version"),)


class AlertRule(IdMixin, Base):
    __tablename__ = "alert_rules"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    metric: Mapped[str] = mapped_column(String(50))
    condition: Mapped[str] = mapped_column(String(5))  # > >= < <=
    threshold: Mapped[float] = mapped_column(Float)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    severity: Mapped[str] = mapped_column(String(10), default="medium")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class AuditLog(IdMixin, Base):
    __tablename__ = "audit_logs"
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(100))
    resource_type: Mapped[str] = mapped_column(String(50))
    resource_id: Mapped[str | None] = mapped_column(String(64))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    meta: Mapped[dict] = mapped_column("metadata", JSONType, default=dict)


class ServiceNode(IdMixin, Base):
    __tablename__ = "service_nodes"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))  # service | database | cache | queue | server | external
    server_id: Mapped[str | None] = mapped_column(ForeignKey("servers.id", ondelete="SET NULL"))
    importance: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_service_org_name"),)


class ServiceDependency(IdMixin, Base):
    """Directed edge: ``source`` depends on ``target``."""
    __tablename__ = "service_dependencies"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("service_nodes.id", ondelete="CASCADE"))
    target_id: Mapped[str] = mapped_column(ForeignKey("service_nodes.id", ondelete="CASCADE"))
    __table_args__ = (UniqueConstraint("source_id", "target_id", name="uq_dep_edge"),)


class TaskRecord(IdMixin, Base):
    """Idempotency ledger for background tasks (at-least-once delivery + dedupe)."""
    __tablename__ = "task_records"
    task_key: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))  # done | failed | dead
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class AnalysisOutbox(Base):
    """Pending until published; completed after the analysis handler commits."""
    __tablename__ = "analysis_outbox"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[str] = mapped_column(ForeignKey("servers.id", ondelete="CASCADE"))
    event_ids: Mapped[list[str]] = mapped_column(JSON)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    available_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    failed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    traceparent: Mapped[str | None] = mapped_column(String(55))
    __table_args__ = (
        Index("ix_outbox_pending_host", "server_id", "id",
              postgresql_where=text("completed_at IS NULL AND failed_at IS NULL"),
              sqlite_where=text("completed_at IS NULL AND failed_at IS NULL")),
        Index("ix_outbox_dispatchable", "available_at", "id",
              postgresql_where=text("completed_at IS NULL AND failed_at IS NULL"),
              sqlite_where=text("completed_at IS NULL AND failed_at IS NULL")),
        Index("ix_outbox_completed_at", "completed_at"),
        Index("ix_outbox_failed_at", "failed_at"),
    )


class DetectorCheckpoint(Base):
    __tablename__ = "detector_checkpoints"
    server_id: Mapped[str] = mapped_column(ForeignKey("servers.id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[dict] = mapped_column(JSONType)


class AIOutbox(IdMixin, Base):
    __tablename__ = "ai_outbox"
    kind: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[str] = mapped_column(String(32))
    priority: Mapped[int] = mapped_column(Integer)
    available_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    failed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(120))
    __table_args__ = (
        Index("ix_ai_outbox_ready", "available_at", "id",
              postgresql_where=text("completed_at IS NULL AND failed_at IS NULL"),
              sqlite_where=text("completed_at IS NULL AND failed_at IS NULL")),
    )
