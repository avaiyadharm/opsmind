# V2 architectural decisions

- Keep the existing agent, modular API, worker processes and public telemetry contract. Diagnostic evidence can gain optional fields without requiring agent updates.
- Run evaluation with separate report and model directories. Existing deployments can continue to load their registered artifacts.
- Preserve the deployed detector's window, absolute rise threshold and R² threshold until a matched comparison justifies tuning. A temporal correctness fix can be validated without promoting a new model.
- Treat offline period boundaries explicitly. A missing segment cannot supply evidence that a resource rose steadily throughout that segment.

- Make PostgreSQL authoritative for pending and completed analysis. Acknowledgements, retries and leases remain broker operations. The database checks old uncompleted publications even after Redis has accepted them.
- Store only bounded detector state and the model and feature configuration needed to reject incompatible snapshots. Fall back to chronological historical warm-up when the stored version is incompatible.
- Give current observations, historical records and reference documents different claim types. The assistant uses verifiable excerpts for factual statements. Cited hypotheses retain a separate unverified presentation.
- Keep tracing opt-in and pass only internally minted trace context across the broker. Keep rule-first model routing opt-in until a live comparison supports wider rollout.
