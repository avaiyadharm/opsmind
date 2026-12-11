# V3 optimization plan

1. Stabilize the dependency audit and browser CI. Preserve the V2 reports and snapshot current measurements.
2. Investigate public-series errors with paired experiments. Record point confusion counts and event delays. Use independent data for candidate selection and promotion.
3. Evaluate live diagnosis and retrieval on independently judged scenarios. Record fallback separately.
4. Extend durable publication to diagnosis and indexing. Test partial failures and shard recovery.
5. Measure PostgreSQL intake, worker throughput, agent overhead and WebSocket delivery under comparable load. Verify deployment and hosted CI within the authorized scope.
