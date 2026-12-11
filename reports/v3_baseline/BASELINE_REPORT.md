# V3 baseline

Revision 993e7ae. The NAB results in this directory are a fresh native-feature rerun on the pinned three-series subset. Historical V1 and V2 results remain in their original directories. Hosted CI run 2 failed on the reviewed revision. Current PostgreSQL throughput, live diagnosis and independent retrieval quality have no V3 baseline yet.

The broad regression attempt under macOS process restrictions passed 146 checks, skipped seven, failed two collector checks and hit one loopback setup error. The final verification run uses the permissions needed by those checks.

The existing 30-query MiniLM workload returned hybrid Recall@5 1.00, MRR 0.9833 and median lookup time 21.16 ms. This rerun used cached model weights and local Qdrant. Reranking and larger independent evaluation were outside this run.
