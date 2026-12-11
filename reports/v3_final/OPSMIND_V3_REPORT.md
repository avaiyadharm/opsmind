# OpsMind V3 stabilization and public-series experiment

The stabilization pass starts from V2 revision 993e7ae. It confirms the hosted browser installation failure, pins the E2E runner to Ubuntu 24.04, saves browser failure artifacts and resolves the audited PostCSS warnings. The hosted fix awaits an authorized push.

The native-feature comparison reproduces the V2 public pilot. The causal feature experiment raises point F1 on the two anomaly-bearing NAB splits, with extra false alarms on both. Public CPU performance remains weak, so the candidate stays in the evaluation harness. [Paired results](ML_EXPERIMENT.md)

The broader V3 brief remains open. Independent RAG and live-model evaluation, durable diagnosis and indexing, production throughput, and Kubernetes are tracked in [V3 progress](../../V3_PROGRESS.md).
