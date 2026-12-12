# Assistant generalization report

## Root cause and repair

Previous chat logic matched a small glossary and conversational phrase list. Unknown questions defaulted to knowledge search. The completion prompt allowed only evidence claims, and the assistant skipped the model entirely when no retrieved evidence was available. This made general conversation depend on the uploaded infrastructure documents.

The glossary and phrase-based answers were removed. General turns now use a dedicated plain-language prompt without an evidence tool. Potentially infrastructure-specific questions can produce a bounded, schema-constrained plan. The backend checks the plan against a read-only tool registry, retains the existing organization scope, and verifies generated operational claims against currently retrieved evidence. Explicit data rankings and lists use database results directly. Mixed-mode responses distinguish general explanation from operational evidence.

The assistant sends bounded recent user turns and previous general replies as conversational context. Earlier model output does not become an evidence source. Replies include the actual model, mode, and fallback status. The browser renders buffered responses and retains the existing cancel and timeout behavior. See the [runtime guide](../docs/AI_ASSISTANT_RUNTIME.md).

## Local provider findings

The existing `qwen2.5:3b` exceeded the 26-second deadline in the first general-question test. The local API was switched to the already installed `qwen2.5:1.5b` in the local environment and running API container. A structured-only trial on the smaller model still misclassified general questions. For example, it correctly explained how salt lowers water’s freezing point but labeled the answer as knowledge retrieval. It also rewrote a busiest-host question into “highest CPU usage” while labeling it general. The final pipeline uses plain generation for conversation and reserves schema-constrained routing for possible live-data requests. A ranked rewrite from an apparently misclassified reply can call the scoped fleet tool. Free-text operational claims from that reply are discarded.

## Verification in the running application

The evaluation used the local Docker API and Chromium against the rebuilt Next.js frontend. I sent prompts through the authenticated chat endpoint and checked the returned mode, provider, fallback, and evidence. Browser checks also verified that the network response succeeded, the loading state reset, and the provider label rendered. These were bounded local checks, with exploratory prompts separate from the unit tests. No broad accuracy claim follows from this sample.

| Prompt | Path | Observed result |
| --- | --- | --- |
| What is OS? | Ollama, 7.56 s | Defined an operating system and described resource management. Returned zero retrieved items. The previous UI returned unrelated runbooks for this prompt. |
| Why does salt make ice melt? | Ollama, 7.41 s | Explained freezing-point depression without retrieval. |
| Can you give a simple practical example? | Ollama, 8.70 s | Connected the answer to the previous ice question with a windshield example. |
| What is the difference between a semaphore and a mutex? | Ollama, 7.90 s | Described mutual exclusion and shared-resource access. Omitted the distinction between semaphore permits and mutex ownership. |
| Why do headphones reduce outside noise? | Ollama, 9.44 s in Chromium | Responded without retrieval. Conflated sound conversion and sound isolation, so this was a relevance pass and a correctness miss. |
| Give me a practical example of that. | Ollama, 9.97 s in Chromium | Continued the headphone discussion with a coffee-shop example. |
| Which server has the highest CPU usage? | Scoped fleet query, 0.09 s in Chromium | Returned one cited telemetry item. |
| Summarize recent incidents. | Scoped incident query, 0.05 s | Returned six recorded evidence items. |
| Which host is working the hardest? | Semantic routing then scoped fleet query, 3.10 s | An early attempt returned a generic error after unrelated conversation. A fresh retest returned a cited latest CPU observation. |

The verified operational routes used current evidence. No unsupported operational assertions were found in the checked ranking output, and unit tests check that invented references and unknown tool names cannot enter the operational evidence path. The recorded browser turns had zero stuck loading states and zero fallback responses. The provider timed out in the earlier 3B trial. Timing here is wall-clock time including API and model execution. An independently reviewed held-out suite and representative correctness, intent, fallback, repetition and p95 estimates remain outstanding.

## Changed components and automated checks

- Chat orchestration and prompts in `ai_engine/assistant.py` and `ai_engine/prompts/templates.py`.
- Schema-aware completion and existing circuit breaker integration in `ai_engine/providers/`.
- Chat metadata, deadlines and evidence access in `backend/app/api/routes/ai.py`, `backend/app/schemas/knowledge.py`, `backend/app/services/diagnosis_service.py` and `ai_engine/tools/registry.py`.
- History, answer source and fallback states in `frontend/app/(app)/assistant/page.tsx` and `frontend/services/api.ts`.
- Regression coverage in `tests/unit/test_ai.py` and `backend/tests/test_pipeline.py`. The focused Python suite passed all 34 tests in 21.50 seconds. Ruff, frontend linting, TypeScript checks and the frontend production image build also passed.

## Remaining limitations

The local small model can still misclassify ambiguous or mixed questions. The planner selects one tool per turn. Arbitrary historical comparisons and persistent references to named operational entities are not implemented. General explanations are model-generated and can be wrong. The NDJSON endpoint delivers buffered verified output, and this pass does not implement token-level provider streaming.
