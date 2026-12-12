from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORM


class DocumentOut(ORM):
    id: str
    title: str
    source: str
    document_type: str
    mime_type: str
    content_hash: str
    version: int
    processing_status: str
    error: str | None
    chunk_count: int
    meta: dict[str, Any]
    uploaded_at: datetime


class ChunkOut(ORM):
    id: str
    ordinal: int
    heading: str
    page: int | None
    text: str
    token_count: int


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    mode: Literal["sparse", "dense", "hybrid", "hybrid_rerank", "adaptive"] = "hybrid"
    top_k: int = Field(5, ge=1, le=20)
    document_types: list[str] | None = None


class SearchHit(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    heading: str
    page: int | None
    text: str
    score: float
    ranks: dict[str, int]
    citation: str


class SearchOut(BaseModel):
    hits: list[SearchHit]
    timings_ms: dict[str, float]
    embedding_model: str
    reranker: str | None


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=20)
    server_id: str | None = None
    stream: bool = False


class ChatOut(BaseModel):
    answer: str
    evidence: list[dict[str, Any]]
    tools_used: list[str]
    model_name: str
    insufficient_evidence: bool
    trace: list[dict[str, Any]]
    mode: str = "operational"
    fallback_reason: str | None = None


class DiagnoseIn(BaseModel):
    incident_id: str
