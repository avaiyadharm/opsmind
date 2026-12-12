# OpsMind walkthrough transcript

The recording is silent. The captions and interactions below describe the walkthrough in order.

| Scene | Captions and interaction |
| --- | --- |
| Introduction | **OpsMind.** AI-powered infrastructure intelligence. All infrastructure shown is simulated. |
| Infrastructure overview | Four simulated Linux hosts report through the authenticated telemetry stream. |
| Server inventory and detail | Inspect the latest CPU, memory, and disk measurements. Open `web-01` to view host history, network rates, and process snapshots. |
| Live metrics, processes, and logs | Select a host and observe resource trends as new samples arrive. Inspect read-only process snapshots and recorded simulator logs. |
| CPU anomaly | The simulator sends a CPU spike. The analysis worker opens the corresponding incident. |
| Incident investigation | Observed facts are listed separately from rule-generated hypotheses and advisory next steps. |
| Conversational AI | Ask how backpressure protects a busy queue, then ask for a one-sentence example involving an image-processing queue. Ollama generates both replies. A question about the highest server CPU usage returns a cited telemetry record. |
| Knowledge retrieval | Search for CPU saturation. Hybrid retrieval displays ranked passages from the indexed knowledge base with source references. |
| Service dependencies | Inspect the declared graph linking the synthetic fleet to applications and data services. |
| Model evaluation and background processing | Inspect measured synthetic detector results and the organization job queue. |
| Light theme and close | The same overview is available in light mode. Explore the OpsMind source repository. |
