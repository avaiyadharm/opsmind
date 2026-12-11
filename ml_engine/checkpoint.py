"""Validated JSON for restoring a single host's bounded inference state."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError, field_validator

from ml_engine.features.online_features import timestamp_seconds
from ml_engine.features.windows import RingBuffer
from ml_engine.preprocessing.clean import RAW_COLUMNS


class TrendState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, list[tuple[FiniteFloat, FiniteFloat]]]
    rises: dict[str, list[FiniteFloat]]
    seen: int = Field(ge=0)
    latest: FiniteFloat


class HostCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int
    config: dict
    rows: list[dict[str, FiniteFloat | None]]
    scores: list[FiniteFloat]
    pending: list[FiniteFloat]
    seen: int = Field(ge=0)
    streak: int = Field(ge=0)
    threshold: FiniteFloat | None
    trend: TrendState | None

    @field_validator("rows")
    @classmethod
    def validate_order(cls, rows):
        previous = float("-inf")
        for row in rows:
            t = row.get("timestamp")
            if t is None or t <= previous or set(row) != {"timestamp", *RAW_COLUMNS}:
                raise ValueError("Incompatible telemetry row")
            previous = t
        if not rows:
            raise ValueError("Empty host history")
        return rows


def ring(values: list, size: int) -> RingBuffer:
    buffer: RingBuffer = RingBuffer(size)
    for value in values:
        buffer.append(value)
    return buffer


def configuration(det) -> dict:
    trend = det.trend
    return {"model": det.model_label, "features": list(det.strategy.features), "history": det.history,
            "debounce": det.min_consecutive, "warmup": det.calibration_samples, "quantile": det.host_quantile,
            "recalibrate_every": det.recalibrate_every, "sustained": det.sustained,
            "trend": None if trend is None else [trend.window, trend.min_rise, trend.min_r2, trend.warmup,
                                                  trend.host_quantile, trend.interval, trend.max_gap]}


def serialize(det, server: str) -> dict | None:
    with det._locks[hash(server) % len(det._locks)]:
        if server not in det._buffers:
            return None
        rows = [{"timestamp": timestamp_seconds(row["timestamp"]), **{k: row.get(k) for k in RAW_COLUMNS}}
                for row in det._buffers[server].to_list()]
        trend = det.trend.snapshot(server) if det.trend else None
        return HostCheckpoint(schema_version=1, config=configuration(det), rows=rows,
                              scores=det._scores[server].to_list() if server in det._scores else [],
                              pending=det._pending.get(server, []), seen=det._seen.get(server, 0),
                              streak=det._streak.get(server, 0), threshold=det._host_thr.get(server),
                              trend=trend).model_dump(mode="json")


def restore(det, server: str, payload: Any) -> bool:
    try:
        saved = HostCheckpoint.model_validate(payload)
    except ValidationError:
        return False
    cap = max(1, det.calibration_samples * 4)
    if (saved.schema_version != 1 or saved.config != configuration(det) or len(saved.rows) > det.history
            or len(saved.scores) > cap or len(saved.pending) > det.sustained):
        return False
    with det._locks[hash(server) % len(det._locks)]:
        if saved.trend:
            if (not det.trend or saved.trend.latest != saved.rows[-1]["timestamp"]
                    or not det.trend.restore(server, saved.trend)):
                return False
        elif det.trend:
            det.trend.reset_host(server)
        det._buffers[server] = ring(saved.rows, det.history)
        det._latest[server] = saved.rows[-1]["timestamp"]
        det._scores[server] = ring(saved.scores, cap)
        det._pending[server] = saved.pending
        det._seen[server], det._streak[server] = saved.seen, saved.streak
        if saved.threshold is not None:
            det._host_thr[server] = saved.threshold
        else:
            det._host_thr.pop(server, None)
    return True
