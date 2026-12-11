# Replay security review

The public artifact consists of HTML, CSS, JavaScript, platform response headers, and a bounded snapshot. It has no FastAPI service, auth session, runtime LLM, database origin, forms, or mutations. The demo never shares OpsMind credentials. Its policy allows scripts, CSS, and snapshot retrieval from the same origin and blocks framing on deployments that apply the supplied headers.

The exporter checks the organization and the four built-in simulated hosts and selects only replay fields from the recorder's disposable SQLite database. It excludes account and agent records, raw logs, tokens, environment configuration, internal identifiers, and raw vector documents. Evidence entries contain labels, types, and titles. Keep the exporter tied to freshly generated synthetic recordings.

The playback controls each run one bounded timer in the visitor's browser. Reset changes only the page state. The browser tests verify that API mutation paths are unavailable. The custom 404 page prevents unknown routes from serving the replay as a successful response on Pages. The eight Python dependency advisories in the [V4 inventory](../../reports/v4_final/dependency_audit.json) apply to the OpsMind Python dependency set and do not execute in the static replay. They still require review before exposing a full-stack demo.
