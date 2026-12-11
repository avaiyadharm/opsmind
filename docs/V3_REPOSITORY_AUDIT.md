# V3 repository audit

Reviewed revision 993e7aefbc3b32d03d23b25453b4a7c6bb72e149.

| Source and function | Status and finding | Severity | Validation |
| --- | --- | --- | --- |
| `.github/workflows/ci.yml`, E2E job | Historical hosted run 2 failed. The E2E job used ubuntu-latest with Playwright 1.56.1. | High | Pin Ubuntu 24.04, retain failure artifacts, then verify a hosted run after an authorized push. |
| `frontend/package-lock.json`, PostCSS | The production audit reported two entries from the PostCSS dependency chain. | High | Upgrade the direct and Next.js transitive resolution and rerun the audit and production build. |
| `ml_engine/evaluation/public_series.py`, benchmark | Verified on three local NAB CPU series. Native level scores often miss changes within very long label windows. | High | Compare causal changes and residuals at the same validation quantile and count false positives alongside earlier hits. |
| `backend/app/services/incident_service.py`, IncidentUpdate.publish | Partial delivery recovery. Diagnosis publication follows the incident transaction. | High | Add durable diagnosis intents and test crash after commit. |
| `backend/app/services/knowledge_service.py`, upload and index_document | Partial. Upload commits before queue publication. The vector and database updates have separate commit boundaries. | High | Test durable indexing dispatch and retry after partial vector writes. |
| `ai_engine/claims.py`, verify_claims | Implemented with scripted checks. Live coverage, semantic support and abstention quality remain unmeasured for V3. | Medium | Score supported claims and useful answers separately from fallback success. |
| `rag_engine/evaluation/evaluate.py`, run | Implemented and measured on a small authored corpus. Independent evaluation remains open. | Medium | Use a larger independently judged corpus with hard negatives. |
