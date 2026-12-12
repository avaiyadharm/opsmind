# AI assistant debugging report

## Observed behavior

The running Compose stack used PostgreSQL, Redis, hashing embeddings, and Ollama with `qwen2.5:3b` and a 180-second provider timeout. The backend access log recorded a completed chat request at **56,929.8 ms**, followed by a successful HTTP response. This demonstrates a long wait. It does not demonstrate that every reported hang was permanent.

The previous frontend showed only loading dots while the backend gathered evidence, ran a full model completion, verified claims and committed the audit event. The NDJSON response began after those steps, and the client had no abort deadline. Routing also always appended knowledge search, so ordinary greetings and unrelated questions could trigger retrieval and generation. The browser sent its entire message list even though the API accepts at most 20 history entries.

Both `qwen2.5:3b` and `qwen2.5:1.5b` were installed. A direct, five-token prompt against the existing local `qwen2.5:3b` model returned `Ready` in **5.945 s**. No models were downloaded.

## Repairs

- Added immediate, distinct replies for greetings, capabilities and common technical concepts. Routed operational questions to a relevant read-only tool.
- Used database ordering for fleet metric rankings and process snapshots. Applied tenant, incident severity, memory and log filters through scoped queries.
- Added a bounded follow-up for references such as “that server” after a ranking. The answer discloses that the ranking is recalculated.
- Set a model deadline and provided a cited deterministic fallback. Preserved claim verification before releasing model output. The existing NDJSON API retains its metadata, delta and done events after verification.
- Switched the browser to the authenticated JSON client, bounded history and added cancellation and explicit loading status. Added status for the configured provider and validated the Ollama model tag.
- Retained existing model, volume and provider settings. See [startup and configuration](../docs/AI_ASSISTANT_RUNTIME.md).

## Verification

Thirty focused Python tests passed across assistant, pipeline and end-to-end workflow files. Coverage included prompt claim rejection, missing telemetry, provider timeout fallback, ranking, follow-up, and cross-organization denial. Ruff, Mypy, frontend ESLint and TypeScript passed.

The rebuilt API and frontend were exercised through Chromium on localhost. The six direct browser answers returned in **64–101 ms** in the final run. That included a greeting (85 ms), CPU ranking (79 ms), the memory follow-up (64 ms), memory incidents (101 ms with six sources), and an Isolation Forest explanation (73 ms). A runbook request fell back with **four document citations in 12.26 s**. Interrupting the subsequent browser request restored the Send control.

During local rollout, a mixed developer image served a previous RAG package without `search_with_timings` and returned a retrieval error. Rebuilding the local API with matching retrieval and ML source restored runbook results. The local validation reused the existing dependency image and used a temporary Compose image override. It did not change database volumes or the configured provider.

## Limits

Arbitrary pronoun resolution, arbitrary hostname extraction, and historical time-window comparisons need further work. Incident answers list up to six matches, and log investigation shows grouped signatures. Live model output depends on the local runtime and may fall back within the deadline. Provider status reports model availability and configuration, with model generation tested separately.
