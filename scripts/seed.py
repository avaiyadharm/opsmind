"""Seed a demonstration organisation (idempotent).

    python scripts/seed.py

Creates: "OpsMind Demo" org, admin/operator/viewer users, an enrollment key, simulated
server records, a declared service-dependency graph, alert rules, and indexes the
bundled knowledge base. Credentials are written to ./.demo-credentials (chmod 600,
git-ignored) — never printed into logs.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.core.config import get_settings  # noqa: E402
from app.core.container import build_container  # noqa: E402
from app.core.security import hash_password, hash_token  # noqa: E402
from app.database.migrate import upgrade_to_head  # noqa: E402
from app.database.session import get_sessionmaker  # noqa: E402
from app.models import (  # noqa: E402
    AlertRule,
    KnowledgeDocument,
    Membership,
    Organization,
    Server,
    ServiceDependency,
    ServiceNode,
    User,
)
from app.services import knowledge_service  # noqa: E402
from sqlalchemy import select  # noqa: E402

ORG = "OpsMind Demo"
SERVERS = [("web-01", 3), ("db-01", 3), ("cache-01", 2), ("worker-01", 1)]
SERVICES = [("load-balancer", "load_balancer", None, 3), ("web-frontend", "service", "web-01", 2),
            ("api-service", "service", "web-01", 3), ("postgres", "database", "db-01", 3),
            ("redis", "cache", "cache-01", 2), ("job-worker", "service", "worker-01", 1),
            ("payments-api", "external", None, 2)]
EDGES = [("load-balancer", "web-frontend"), ("web-frontend", "api-service"), ("api-service", "postgres"),
         ("api-service", "redis"), ("api-service", "payments-api"), ("job-worker", "postgres"), ("job-worker", "redis")]
RULES = [("Disk almost full", "disk_usage", ">=", 95, 0, "high"),
         ("Sustained CPU saturation", "cpu_usage", ">=", 98, 60, "medium")]
CRED_FILE = Path(os.environ.get("OPSMIND_DEMO_CREDENTIALS_FILE", ROOT / ".demo-credentials"))


async def main() -> None:
    upgrade_to_head()
    creds = json.loads(CRED_FILE.read_text()) if CRED_FILE.exists() else {}
    async with get_sessionmaker()() as s:
        org = (await s.execute(select(Organization).where(Organization.name == ORG))).scalar_one_or_none()
        if org is None:
            org = Organization(name=ORG)
            s.add(org)
            await s.flush()
        if "enrollment_key" not in creds:
            creds["enrollment_key"] = "enr_" + secrets.token_urlsafe(24)
        org.settings = {**org.settings, "enrollment_key_hash": hash_token(creds["enrollment_key"])}
        for role in ("admin", "operator", "viewer"):
            email = f"{role}@opsmind.local"
            pw = creds.get(f"{role}_password") or os.environ.get("OPSMIND_DEMO_PASSWORD") or secrets.token_urlsafe(12) + "1a"
            creds[f"{role}_password"] = pw
            u = (await s.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if u is None:
                u = User(name=f"Demo {role.title()}", email=email, password_hash=hash_password(pw), role=role)
                s.add(u)
                await s.flush()
                s.add(Membership(organization_id=org.id, user_id=u.id, role=role))
            else:
                u.password_hash = hash_password(pw)
        servers = {}
        for host, importance in SERVERS:
            mid = f"sim-{host}"
            srv = (await s.execute(select(Server).where(Server.organization_id == org.id, Server.machine_id == mid))).scalar_one_or_none()
            if srv is None:
                srv = Server(organization_id=org.id, machine_id=mid, hostname=host, is_simulated=True, status="offline",
                             importance=importance, operating_system="Linux (simulated)")
                s.add(srv)
                await s.flush()
            servers[host] = srv.id
        nodes = {}
        for name, kind, host, imp in SERVICES:
            n = (await s.execute(select(ServiceNode).where(ServiceNode.organization_id == org.id, ServiceNode.name == name))).scalar_one_or_none()
            if n is None:
                n = ServiceNode(organization_id=org.id, name=name, kind=kind, server_id=servers.get(host), importance=imp)
                s.add(n)
                await s.flush()
            nodes[name] = n.id
        for a, b in EDGES:
            if not (await s.execute(select(ServiceDependency).where(ServiceDependency.source_id == nodes[a],
                                                                    ServiceDependency.target_id == nodes[b]))).first():
                s.add(ServiceDependency(organization_id=org.id, source_id=nodes[a], target_id=nodes[b]))
        for name, metric, cond, thr, dur, sev in RULES:
            if not (await s.execute(select(AlertRule).where(AlertRule.organization_id == org.id, AlertRule.name == name))).first():
                s.add(AlertRule(organization_id=org.id, name=name, metric=metric, condition=cond, threshold=thr,
                                duration_seconds=dur, severity=sev))
        await s.commit()

        c = build_container(get_settings())
        existing = set((await s.execute(select(KnowledgeDocument.source).where(KnowledgeDocument.organization_id == org.id))).scalars())
        n_docs = 0
        for f in sorted((ROOT / "knowledge_base").rglob("*.md")):
            if f.name in existing:
                continue
            dtype = {"runbooks": "runbook", "documentation": "documentation", "sample_incidents": "incident_report"}[f.parent.name]
            doc = await knowledge_service.upload(s, c, org.id, f.name, f.read_bytes(), dtype, enqueue=False)
            await knowledge_service.index_document(s, c, doc.id)
            n_docs += 1
    CRED_FILE.write_text(json.dumps(creds, indent=2))
    CRED_FILE.chmod(0o600)
    print(f"Seeded '{ORG}': {len(SERVERS)} simulated servers, {len(SERVICES)} services, {len(RULES)} alert rules, "
          f"{n_docs} new knowledge documents indexed.")
    print(f"Demo logins (admin/operator/viewer @opsmind.local) and the agent enrollment key are in {CRED_FILE.name}")


if __name__ == "__main__":
    asyncio.run(main())
