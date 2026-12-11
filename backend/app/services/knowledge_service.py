"""Knowledge base: upload -> validate -> dedupe -> chunk -> embed -> index (Qdrant + DB)."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import Container
from app.core.errors import AppError, Conflict, NotFound
from app.models import AIOutbox, Incident, KnowledgeChunk, KnowledgeDocument
from rag_engine.chunking.chunker import chunk_pages
from rag_engine.loaders.loaders import DocumentError, load
from rag_engine.pipeline import ChunkRecord

log = logging.getLogger("opsmind.knowledge")
DOC_TYPES = ("runbook", "documentation", "incident_report", "postmortem", "other")


async def upload(session: AsyncSession, c: Container, org_id: str, filename: str, data: bytes, document_type: str,
                 title: str | None = None, source: str | None = None, enqueue: bool = True) -> KnowledgeDocument:
    if document_type not in DOC_TYPES:
        raise AppError(f"document_type must be one of {DOC_TYPES}")
    try:
        loaded = load(filename, data, c.settings.max_upload_bytes, title)
    except DocumentError as exc:
        raise AppError(str(exc)) from exc
    dup = (await session.execute(select(KnowledgeDocument).where(KnowledgeDocument.organization_id == org_id,
                                                                 KnowledgeDocument.content_hash == loaded.content_hash))).scalar_one_or_none()
    if dup:
        raise Conflict("identical document already uploaded", {"document_id": dup.id})
    prev_version = (await session.execute(select(KnowledgeDocument.version).where(
        KnowledgeDocument.organization_id == org_id, KnowledgeDocument.title == loaded.title)
        .order_by(KnowledgeDocument.version.desc()))).scalars().first()
    doc = KnowledgeDocument(organization_id=org_id, title=loaded.title, source=(source or filename)[:300],
                            document_type=document_type, mime_type=loaded.mime_type, content_hash=loaded.content_hash,
                            version=(prev_version or 0) + 1, processing_status="pending", meta=loaded.metadata)
    session.add(doc)
    await session.flush()
    chunks = chunk_pages(loaded.pages, 500, 75)
    session.add_all([KnowledgeChunk(id=f"{doc.id}-{ch.ordinal}", document_id=doc.id, organization_id=org_id,
                                    ordinal=ch.ordinal, heading=ch.heading[:300], page=ch.page, text=ch.text,
                                    token_count=ch.token_count) for ch in chunks])
    doc.chunk_count = len(chunks)
    if enqueue:
        schedule_index(session, doc)
    await session.commit()
    return doc


def schedule_index(session: AsyncSession, doc: KnowledgeDocument) -> None:
    doc.processing_status = "pending"
    doc.error = None
    session.add(AIOutbox(kind="index_document", resource_id=doc.id, priority=3))


async def index_document(session: AsyncSession, c: Container, document_id: str, *, durable: bool = False) -> int:
    await session.execute(update(KnowledgeDocument).where(KnowledgeDocument.id == document_id)
                          .values(processing_status=KnowledgeDocument.processing_status))
    doc = await session.get(KnowledgeDocument, document_id)
    if doc is None:
        return 0
    doc.processing_status = "processing"
    if not durable:
        await session.commit()
    try:
        rag = await c.rag()
        rows = (await session.execute(select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id)
                                      .order_by(KnowledgeChunk.ordinal))).scalars().all()
        records = [_record(r, doc) for r in rows]
        await asyncio.to_thread(rag.delete_document, doc.organization_id, doc.id)  # idempotent re-index
        await asyncio.to_thread(rag.index, records)
        doc.processing_status, doc.error = "indexed", None
        doc.meta = {**doc.meta, "embedding_model": rag.embedder.name, "embedding_dim": rag.embedder.dim}
    except Exception as exc:
        if durable:
            raise
        doc.processing_status, doc.error = "failed", f"{type(exc).__name__}: {exc}"[:1000]
        await session.commit()
        raise
    await session.commit()
    return len(records)


def _record(r: KnowledgeChunk, doc: KnowledgeDocument) -> ChunkRecord:
    return ChunkRecord(r.id, doc.id, doc.organization_id, doc.title, r.heading, r.text, doc.document_type, r.page, r.ordinal)


async def ensure_loaded(session: AsyncSession, c: Container, org_id: str) -> set[str]:
    """Reconcile the local text cache with PostgreSQL across API and worker processes."""
    rag = await c.rag()
    async with c.knowledge_cache_lock:
        indexed = set(await session.scalars(
            select(KnowledgeDocument.id).where(
                KnowledgeDocument.organization_id == org_id, KnowledgeDocument.processing_status == "indexed",
            )
        ))
        cached = {chunk.document_id for chunk in rag.chunks.all(org_id)}
        for removed in cached - indexed:
            rag.chunks.remove_document(org_id, removed)
        missing = indexed - cached
        if missing:
            rows = (await session.execute(
                select(KnowledgeChunk, KnowledgeDocument).join(KnowledgeDocument).where(
                    KnowledgeChunk.organization_id == org_id, KnowledgeDocument.id.in_(missing),
                    KnowledgeDocument.organization_id == org_id, KnowledgeDocument.processing_status == "indexed",
                )
            )).all()
            rag.chunks.add([_record(chunk, doc) for chunk, doc in rows])
    return indexed


async def search(session: AsyncSession, c: Container, org_id: str, query: str, mode: str = "hybrid", top_k: int = 5,
                 document_types: list[str] | None = None):
    indexed = await ensure_loaded(session, c, org_id)
    rag = await c.rag()
    if mode == "hybrid_rerank" and rag.reranker is None:
        mode = "hybrid"
    results, timings = await asyncio.to_thread(rag.search_with_timings, org_id, query, mode, top_k, 20, document_types)
    return [hit for hit in results if hit.chunk.document_id in indexed], timings, rag


async def delete_document(session: AsyncSession, c: Container, org_id: str, document_id: str) -> None:
    doc = (await session.execute(select(KnowledgeDocument).where(KnowledgeDocument.id == document_id,
                                                                 KnowledgeDocument.organization_id == org_id))).scalar_one_or_none()
    if doc is None:
        raise NotFound("document not found")
    await session.execute(update(KnowledgeDocument).where(KnowledgeDocument.id == doc.id)
                          .values(processing_status=KnowledgeDocument.processing_status))
    rag = await c.rag()
    await asyncio.to_thread(rag.delete_document, org_id, doc.id)
    await session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc.id))
    await session.delete(doc)
    await session.commit()


async def incident_to_document(session: AsyncSession, c: Container, inc: Incident, hostname: str, diagnosis_summary: str | None) -> KnowledgeDocument | None:
    """Resolved incidents become retrievable knowledge for future diagnoses."""
    body = (f"# Incident Report: {inc.title}\n\n## Summary\nServer: {hostname}. Severity: {inc.severity}. "
            f"Detected: {inc.detected_at.isoformat()}. Resolved: {inc.resolved_at.isoformat() if inc.resolved_at else 'n/a'}.\n"
            f"Affected metrics: {', '.join(m['metric'] for m in inc.affected_metrics)}.\n\n"
            f"## Description\n{inc.description}\n\n"
            + (f"## AI diagnosis summary (unverified hypotheses)\n{diagnosis_summary}\n\n" if diagnosis_summary else "")
            + f"## Resolution\n{inc.resolution_notes}\n")
    try:
        return await upload(session, c, inc.organization_id, f"incident-{inc.id}.md", body.encode(), "incident_report",
                            title=f"Incident: {inc.title}", source=f"incident:{inc.id}")
    except Conflict:
        return None
