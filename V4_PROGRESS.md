# OpsMind V4 progress

This milestone starts from the V3 commit whose hosted CI passed. Work focuses on durable AI delivery, upload dependency remediation, process selection and evaluation tooling. The full completion gates remain open.

- [Source audit](docs/V4_REPOSITORY_AUDIT.md)
- [Plan](docs/V4_OPTIMIZATION_PLAN.md)
- [Architectural decisions](docs/V4_ARCHITECTURAL_DECISIONS.md)
- [Completion matrix](docs/V4_COMPLETION_MATRIX.md)
- [Measured comparison](reports/OPSMIND_V4_FINAL_REPORT.md)

Local validation passed 158 Python tests with six skips and 82% aggregate
coverage, 46 PostgreSQL and Redis tests on migration 0009, seven Chromium
journeys on simulated telemetry, and the Next.js production build. The
Python dependency gate was exercised with the current inventory, a new
finding and an expired exception.

Continue with a clean, isolated PostgreSQL benchmark that includes workers
and correlated incidents. Record queue saturation and phase latency before
attempting a second tuning pass. Compare detectors on independently labelled
splits before promotion, then score hybrid retrieval and live diagnosis
against human-reviewed labels. The completion matrix lists remaining
deployment and authorization gates.
