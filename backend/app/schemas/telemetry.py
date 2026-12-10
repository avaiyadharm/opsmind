from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORM


class ProcessIn(BaseModel):
    pid: int = Field(ge=0)
    ppid: int | None = None
    name: str = Field(max_length=128)
    status: str | None = Field(None, max_length=32)
    cpu_percent: float | None = Field(None, ge=0, le=100_000)
    memory_percent: float | None = Field(None, ge=0, le=100)
    num_threads: int | None = Field(None, ge=0)
    create_time: float | None = None
    running_seconds: float | None = None


class LogLineIn(BaseModel):
    source: str = Field(max_length=255)
    message: str = Field(max_length=8000)


class MetricEventIn(BaseModel):
    event_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    timestamp: datetime
    cpu_usage: float | None = Field(None, ge=0, le=100)
    memory_usage: float | None = Field(None, ge=0, le=100)
    disk_usage: float | None = Field(None, ge=0, le=100)
    network_sent_rate: float | None = Field(None, ge=0)
    network_recv_rate: float | None = Field(None, ge=0)
    load_avg_1: float | None = Field(None, ge=0)
    process_count: int | None = Field(None, ge=0)
    details: dict[str, Any] = Field(default_factory=dict)
    processes: list[ProcessIn] = Field(default_factory=list, max_length=100)
    logs: list[LogLineIn] = Field(default_factory=list, max_length=500)

    @field_validator("timestamp")
    @classmethod
    def _ts(cls, v: datetime) -> datetime:
        v = v if v.tzinfo else v.replace(tzinfo=UTC)
        now = datetime.now(UTC)
        if v > now + timedelta(minutes=5):
            raise ValueError("timestamp in the future")
        if v < now - timedelta(days=7):
            raise ValueError("timestamp too old")
        return v.astimezone(UTC)


class MetricBatchIn(BaseModel):
    events: list[MetricEventIn] = Field(min_length=1, max_length=200)


class IngestResult(BaseModel):
    accepted: int
    duplicates: int
    event_ids: list[str]


class MetricOut(ORM):
    timestamp: datetime
    cpu_usage: float | None
    memory_usage: float | None
    disk_usage: float | None
    network_sent: float | None
    network_received: float | None
    load_average: float | None
    process_count: int | None
    anomaly_score: float | None = None
    is_anomaly: bool | None = None


class MetricPoint(BaseModel):
    t: datetime
    cpu: float | None = None
    memory: float | None = None
    disk: float | None = None
    net_sent: float | None = None
    net_recv: float | None = None
    load: float | None = None
    processes: float | None = None
    anomaly_score: float | None = None
    anomaly: bool | None = None


class AgentRegisterIn(BaseModel):
    enrollment_key: str = Field(min_length=8, max_length=256)
    hostname: str = Field(min_length=1, max_length=255)
    operating_system: str | None = Field(None, max_length=100)
    kernel_version: str | None = Field(None, max_length=200)
    architecture: str | None = Field(None, max_length=50)
    agent_version: str | None = Field(None, max_length=32)
    machine_id: str = Field(min_length=8, max_length=64)
    simulated: bool = False


class AgentRegisterOut(BaseModel):
    agent_id: str
    token: str
    server_id: str


class HeartbeatIn(BaseModel):
    model_config = {"extra": "allow"}
    buffered: int | None = None
    dropped: int | None = None


class ServerOut(ORM):
    id: str
    hostname: str
    operating_system: str | None
    kernel_version: str | None
    architecture: str | None
    status: str
    is_simulated: bool
    importance: int
    registered_at: datetime
    last_seen: datetime | None
    latest: dict[str, Any]
    agent_version: str | None = None
    active_incidents: int = 0


class AgentOut(ORM):
    id: str
    server_id: str
    version: str | None
    status: str
    last_heartbeat: datetime | None
    created_at: datetime
    heartbeat_info: dict[str, Any]
    hostname: str | None = None


class ProcessOut(ORM):
    pid: int
    parent_pid: int | None
    process_name: str
    cpu_usage: float | None
    memory_usage: float | None
    thread_count: int | None
    status: str | None
    running_seconds: float | None
    timestamp: datetime


class LogOut(ORM):
    id: int
    server_id: str
    timestamp: datetime
    severity: str
    source: str
    message: str
    event_signature: str
    occurrences: int
    hostname: str | None = None


class LogIngestIn(BaseModel):
    lines: list[LogLineIn] = Field(min_length=1, max_length=1000)
