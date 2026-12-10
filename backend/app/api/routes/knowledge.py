from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, UploadFile
from sqlalchemy import func, select

from app.api.dependencies import ContainerDep, OperatorDep, SessionDep, UserDep
from app.core.errors import NotFound, PayloadTooLarge
from app.models import KnowledgeChunk, KnowledgeDocument
from app.schemas.common import Page
from app.schemas.knowledge import ChunkOut, DocumentOut, SearchHit, SearchIn, SearchOut
from app.services import knowledge_service
from app.services.audit import audit
from app.workers.queue import AI_QUEUE, Task

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.post("/documents", response_model=DocumentOut, status_code=201)
async def upload(user: OperatorDep, session: SessionDep, c: ContainerDep, file: UploadFile = File(...),
                 document_type: str = Form("runbook"), title: str | None = Form(None)):
    data = await file.read(c.settings.max_upload_bytes + 1)
    if len(data) > c.settings.max_upload_bytes:
        raise PayloadTooLarge(f"file exceeds {c.settings.max_upload_bytes} bytes")
    doc = await knowledge_service.upload(session, c, user.organization_id, file.filename or "upload.txt", data,
                                         document_type, title)
    audit(session, user.organization_id, user.id, "knowledge.upload", "document", doc.id, filename=file.filename)
    await session.commit()
    return doc


@router.get("/documents", response_model=Page[DocumentOut])
async def list_documents(user: UserDep, session: SessionDep, q: str | None = None, document_type: str | None = None,
                         page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    base = select(KnowledgeDocument).where(KnowledgeDocument.organization_id == user.organization_id)
    if q:
        base = base.where(KnowledgeDocument.title.ilike(f"%{q}%"))
    if document_type:
        base = base.where(KnowledgeDocument.document_type == document_type)
    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar_one()
    rows = (await session.execute(base.order_by(KnowledgeDocument.uploaded_at.desc())
                                  .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return Page(items=[DocumentOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size)


async def _doc(session, user, doc_id) -> KnowledgeDocument:
    d = (await session.execute(select(KnowledgeDocument).where(KnowledgeDocument.id == doc_id,
                                                               KnowledgeDocument.organization_id == user.organization_id))).scalar_one_or_none()
    if d is None:
        raise NotFound("document not found")
    return d


@router.get("/documents/{doc_id}", response_model=DocumentOut)
async def get_document(doc_id: str, user: UserDep, session: SessionDep):
    return await _doc(session, user, doc_id)


@router.get("/documents/{doc_id}/chunks", response_model=list[ChunkOut])
async def chunks(doc_id: str, user: UserDep, session: SessionDep):
    d = await _doc(session, user, doc_id)
    rows = (await session.execute(select(KnowledgeChunk).where(KnowledgeChunk.document_id == d.id)
                                  .order_by(KnowledgeChunk.ordinal))).scalars().all()
    return [ChunkOut.model_validate(r) for r in rows]


@router.delete("/documents/{doc_id}", status_code=204)
async def delete(doc_id: str, user: OperatorDep, session: SessionDep, c: ContainerDep):
    await knowledge_service.delete_document(session, c, user.organization_id, doc_id)
    audit(session, user.organization_id, user.id, "knowledge.delete", "document", doc_id)
    await session.commit()


@router.post("/documents/{doc_id}/reindex", response_model=DocumentOut)
async def reindex(doc_id: str, user: OperatorDep, session: SessionDep, c: ContainerDep):
    d = await _doc(session, user, doc_id)
    d.processing_status = "pending"
    await session.commit()
    await c.queue.enqueue(Task(queue=AI_QUEUE, kind="index_document", payload={"document_id": d.id}, priority=3, key=""))
    return d


@router.post("/search", response_model=SearchOut)
async def search(body: SearchIn, user: UserDep, session: SessionDep, c: ContainerDep):
    results, timings, rag = await knowledge_service.search(session, c, user.organization_id, body.query, body.mode,
                                                           body.top_k, body.document_types)
    return SearchOut(hits=[SearchHit(chunk_id=r.chunk.id, document_id=r.chunk.document_id, title=r.chunk.title,
                                     heading=r.chunk.heading, page=r.chunk.page, text=r.chunk.text, score=r.score,
                                     ranks=r.ranks, citation=r.citation()) for r in results],
                     timings_ms={k: round(v, 2) for k, v in timings.items()}, embedding_model=rag.embedder.name,
                     reranker=getattr(rag.reranker, "name", None))
