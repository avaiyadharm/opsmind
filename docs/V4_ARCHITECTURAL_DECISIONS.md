# V4 architectural decisions

- Keep the ordered telemetry analysis outbox and add a separate AI outbox. AI work has independent priority and no per-host ordering requirement.
- Persist the AI outbox completion marker in the same transaction as the application result. The worker takes a database row lock while processing a delivery. Diagnosis calls and indexing can hold a transaction for their duration. Measure this cost under concurrent load.
- Use database document state to determine retrieval eligibility. Retry indexing by clearing and rebuilding that document's vector records. Qdrant and the database have distinct transaction boundaries.
- Compare process selection on a deterministic in-memory workload. Report whole-agent profiling separately.
