"""Provider factory: configuration -> guarded provider (or None = deterministic rules)."""

from __future__ import annotations

from ai_engine.providers.base import CircuitBreaker, GuardedProvider, LLMProvider
from ai_engine.providers.http_providers import AnthropicProvider, OllamaProvider, OpenAICompatibleProvider


def create_provider(kind: str, model: str, base_url: str = "", api_key: str = "", timeout: float = 60.0,
                    num_thread: int | None = None) -> LLMProvider | None:
    inner: LLMProvider
    if kind == "deterministic":
        return None
    if kind == "ollama":
        inner = OllamaProvider(model, base_url or "http://localhost:11434", timeout, num_thread)
    elif kind == "openai_compatible":
        if not api_key:
            raise ValueError("openai_compatible provider requires OPSMIND_LLM_API_KEY")
        inner = OpenAICompatibleProvider(model, base_url, api_key, timeout)
    elif kind == "anthropic":
        if not api_key:
            raise ValueError("anthropic provider requires OPSMIND_LLM_API_KEY")
        inner = AnthropicProvider(model, api_key, base_url or "https://api.anthropic.com", timeout)
    else:
        raise ValueError(f"unknown LLM provider {kind}")
    return GuardedProvider(inner, CircuitBreaker(threshold=3, reset_seconds=60))
