# OpsMind V4 video transcript

Silent walkthrough with on-screen captions. All visible operational data comes from a simulated run. Times are approximate.

| Time | On screen |
| --- | --- |
| 0:00–0:07 | **OpsMind.** Monitor infrastructure. Detect anomalies. Investigate incidents with evidence. |
| 0:07–0:16 | **Infrastructure overview.** Four simulated Linux hosts update the dashboard through an authenticated WebSocket. |
| 0:16–0:27 | **Server telemetry and process monitoring.** CPU, memory, disk, and network histories appear alongside process snapshots. The host agent uses concurrent collectors and a bounded offline buffer. |
| 0:27–0:35 | **Synthetic CPU spike.** Simulated samples for `web-01` go through the actual ingestion and analysis pipeline, which creates a high-CPU incident. |
| 0:35–0:51 | **Evidence-backed diagnosis.** Deterministic rules assemble observations and cited hypotheses. Metrics, processes, and runbooks supply evidence. Qualitative confidence is advisory, and an operator reviews recommendations. |
| 0:51–1:02 | **Hybrid retrieval.** The assistant searches with BM25 and hashing vectors. Its response includes evidence references. This run uses deterministic responses. |
| 1:02–1:19 | **Engineering views.** The service map shows declared dependencies. ML analytics shows measured model results. Checkpoints restore bounded detector state. Transactional outboxes retain job intent, and admins can inspect and retry failed AI jobs. The captured run had no failed AI jobs. |
| 1:19–1:27 | **OpsMind V4.** Full-stack AIOps engineering platform. [Source repository](https://github.com/avaiyadharm/opsmind). |
