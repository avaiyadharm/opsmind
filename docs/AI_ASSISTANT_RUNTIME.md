# Assistant runtime

Use the existing environment settings in [.env.example](../.env.example). The frontend identifies the configured provider and labels each reply with the provider that actually produced it.

| Mode | Settings |
| --- | --- |
| Lightweight | Set `OPSMIND_LLM_PROVIDER=deterministic` and `OPSMIND_EMBEDDING_BACKEND=hashing`. |
| Local Ollama | Set `OPSMIND_LLM_PROVIDER=ollama` and choose an installed `OPSMIND_LLM_MODEL`. For Compose, keep `COMPOSE_LLM_BASE_URL=http://ollama:11434` unless you run Ollama separately. The host-only development URL is `OPSMIND_LLM_BASE_URL`. |
| Semantic retrieval | Set `OPSMIND_EMBEDDING_BACKEND=sentence-transformers` with `WITH_DL=true` for Compose or run `make setup-dl` for host development. This configuration requires the embedding model to be available. Plan a separate disposable index when evaluating a different embedding configuration. |

Run `docker compose --profile llm up -d --build` for the Compose stack with Ollama. Check installed models with `docker compose --profile llm exec ollama ollama list`. No new model is required for lightweight mode. Query authenticated `GET /api/v1/ai/status` to see provider readiness. For Ollama this checks whether the configured model appears in the local model list. Actual inference can still fail or exceed the chat deadline.

Conversation history is scoped to the open assistant view. Changing the server scope or clearing the conversation discards pending work and history. General replies use a bounded window of user turns and previous general replies. Prior replies are conversational context. Operational claims always require current evidence.

General generation and semantic routing have a 26-second model deadline. Grounded generation has a 12-second deadline, with up to 42 seconds for the entire API call and a 50-second browser deadline. The browser displays the actual model, mode and fallback status after the response arrives. Existing API clients can still request NDJSON delivery of the already-verified answer.
