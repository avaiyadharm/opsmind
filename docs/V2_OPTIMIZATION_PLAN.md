# V2 implementation order

1. Freeze the V1 revision, run isolated baseline suites, and retain raw machine-readable results. Compare accuracy only within identical datasets and protocols.
2. Repair time ordering, timestamp-based trends and unbounded calibration. Replay fixed workloads before and after. Evaluate dataset-specific adapters and challengers on separate temporal splits. Require operator labels for a false-positive claim on real observations.
3. Expand and independently label the retrieval benchmark. Measure retrieval and reranking separately, including abstention on irrelevant queries.
4. Verify diagnosis claims against incident evidence and record model failures separately from fallback successes.
5. Make analysis publication durable, close Redis transfer gaps and verify replay of a crash during each handoff before increasing concurrency.
6. Profile database, API, browser and WebSocket paths against isolated services. Add cross-process traces and deployment configuration.
7. Run authorization, fault recovery, E2E and load suites. Review measured regressions before model promotion, CI publication or deployment.

Public datasets, new model weights, private collection, cluster installation and external publication have separate approval boundaries.
