"""Knowledge base API: validation, dedupe, versioning, chunks, reindex, delete, isolation, failures."""

from backend.tests.helpers import auth, drain, register_and_login

DOC = b"# Runbook: Redis memory\n\n## Symptoms\nOOM command not allowed when used memory > maxmemory.\n\n## Fix\nSet eviction policy.\n"


async def upload(client, h, name="redis.md", data=DOC, dtype="runbook"):
    return await client.post("/api/v1/knowledge/documents", headers=h, files={"file": (name, data, "text/markdown")},
                             data={"document_type": dtype})


async def test_upload_validation_and_dedupe(app_ctx):
    app, client = app_ctx
    h = auth(await register_and_login(client))
    assert (await upload(client, h, dtype="nonsense")).status_code == 400
    assert (await upload(client, h, name="evil.exe", data=b"MZ\x90")).status_code == 400  # type not allowed
    assert (await upload(client, h, name="fake.pdf", data=b"not a pdf")).status_code == 400  # magic bytes
    assert (await upload(client, h, name="empty.md", data=b"")).status_code == 400
    r = await upload(client, h)
    assert r.status_code == 201 and r.json()["processing_status"] == "pending"
    dup = await upload(client, h, name="copy.md")
    assert dup.status_code == 409 and dup.json()["error"]["details"]["document_id"] == r.json()["id"]
    v2 = await upload(client, h, name="redis-v2.md", data=DOC + b"\nUpdated.\n")
    assert v2.status_code == 201 and v2.json()["version"] == 2  # same title, new content -> new version


async def test_chunks_search_reindex_delete(app_ctx):
    app, client = app_ctx
    h = auth(await register_and_login(client))
    doc = (await upload(client, h)).json()
    await drain(app)
    d = (await client.get(f"/api/v1/knowledge/documents/{doc['id']}", headers=h)).json()
    assert d["processing_status"] == "indexed" and d["meta"]["embedding_dim"] == 384
    chunks = (await client.get(f"/api/v1/knowledge/documents/{doc['id']}/chunks", headers=h)).json()
    assert chunks and "maxmemory" in " ".join(c["text"] for c in chunks)
    res = (await client.post("/api/v1/knowledge/search", headers=h, json={"query": "OOM command not allowed", "mode": "sparse"})).json()
    assert res["hits"][0]["document_id"] == doc["id"]
    rr = (await client.post("/api/v1/knowledge/search", headers=h, json={"query": "maxmemory", "mode": "hybrid_rerank"})).json()
    assert rr["reranker"] is None and rr["hits"]  # reranker disabled -> falls back to hybrid
    assert (await client.post(f"/api/v1/knowledge/documents/{doc['id']}/reindex", headers=h)).json()["processing_status"] == "pending"
    await drain(app)
    assert (await client.get(f"/api/v1/knowledge/documents/{doc['id']}", headers=h)).json()["processing_status"] == "indexed"
    assert (await client.delete(f"/api/v1/knowledge/documents/{doc['id']}", headers=h)).status_code == 204
    assert (await client.get(f"/api/v1/knowledge/documents/{doc['id']}", headers=h)).status_code == 404
    res = (await client.post("/api/v1/knowledge/search", headers=h, json={"query": "OOM command not allowed", "mode": "sparse"})).json()
    assert all(hit["document_id"] != doc["id"] for hit in res["hits"])  # gone from BM25 and vectors
    filtered = (await client.get("/api/v1/knowledge/documents?document_type=runbook&q=redis", headers=h)).json()
    assert filtered["total"] == 0


async def test_cross_org_isolation_and_rbac(app_ctx):
    app, client = app_ctx
    a = auth(await register_and_login(client, "a@example.com", "Org A"))
    doc = (await upload(client, a)).json()
    await drain(app)
    b = auth(await register_and_login(client, "b@example.com", "Org B"))
    for path in (f"/api/v1/knowledge/documents/{doc['id']}", f"/api/v1/knowledge/documents/{doc['id']}/chunks"):
        assert (await client.get(path, headers=b)).status_code == 404
    assert (await client.delete(f"/api/v1/knowledge/documents/{doc['id']}", headers=b)).status_code == 404
    res = (await client.post("/api/v1/knowledge/search", headers=b, json={"query": "maxmemory eviction", "mode": "hybrid"})).json()
    assert res["hits"] == []  # Org B never sees Org A's chunks (BM25 and vector filters)
    await client.post("/api/v1/users", headers=a, json={"name": "V", "email": "v@example.com", "password": "viewerpass123",
                                                         "role": "viewer"})
    v = auth((await client.post("/api/v1/auth/login", json={"email": "v@example.com", "password": "viewerpass123"})).json())
    assert (await upload(client, v, name="x.md", data=b"# x\nviewer upload")).status_code == 403


async def test_index_failure_is_recorded(app_ctx, monkeypatch):
    app, client = app_ctx
    h = auth(await register_and_login(client))
    doc = (await upload(client, h)).json()
    rag = await app.state.container.rag()

    def boom(records):
        raise RuntimeError("vector store unavailable")

    monkeypatch.setattr(rag, "index", boom)
    app.state.container.settings.task_max_retries = 0
    await drain(app)
    d = (await client.get(f"/api/v1/knowledge/documents/{doc['id']}", headers=h)).json()
    assert d["processing_status"] == "failed" and "vector store unavailable" in d["error"]


async def test_sparse_cache_refreshes_after_another_process_indexes_or_deletes(app_ctx):
    from app.core.container import build_container
    from app.database.session import get_sessionmaker
    from app.models import KnowledgeDocument
    from app.services.knowledge_service import search

    app, client = app_ctx
    headers = auth(await register_and_login(client))
    original = (await upload(client, headers)).json()
    await drain(app)
    replica = build_container(app.state.container.settings)
    async with get_sessionmaker()() as session:
        org = (await session.get(KnowledgeDocument, original["id"])).organization_id
        assert (await search(session, replica, org, "maxmemory", "sparse"))[0]
    new = (await upload(client, headers, name="other.md", data=b"# DNS\nDNS SERVFAIL resolver timeout")).json()
    await drain(app)
    async with get_sessionmaker()() as session:
        hits, _, _ = await search(session, replica, org, "SERVFAIL", "sparse")
        assert hits[0].chunk.document_id == new["id"]
    assert (await client.delete(f"/api/v1/knowledge/documents/{original['id']}", headers=headers)).status_code == 204
    async with get_sessionmaker()() as session:
        assert (await search(session, replica, org, "maxmemory", "sparse"))[0] == []
