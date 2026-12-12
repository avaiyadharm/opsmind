"""HTTP adapters: Ollama (local), OpenAI-compatible (hosted or local servers), Anthropic.

Credentials come from configuration only (env), never from the frontend.
"""

from __future__ import annotations

import httpx

from ai_engine.providers.base import LLMProvider, Message, ProviderError


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, model: str, base_url: str = "http://localhost:11434", timeout: float = 60.0,
                 num_thread: int | None = None) -> None:
        self.model, self.base_url, self.timeout = model, base_url.rstrip("/"), timeout
        # Match the CPUs actually available. Ollama defaults to the host's logical core count, which
        # inside a CPU-limited container oversubscribes and was measured 5-10x slower here.
        self.num_thread = num_thread

    async def complete(self, messages: list[Message], json_mode: bool = False, max_tokens: int = 1200) -> str:
        return await self._chat(messages, "json" if json_mode else None, max_tokens)

    async def complete_structured(self, messages: list[Message], schema: dict, max_tokens: int) -> str:
        return await self._chat(messages, schema, max_tokens)

    async def _chat(self, messages: list[Message], output_format: str | dict | None, max_tokens: int) -> str:
        body = {"model": self.model, "stream": False, "messages": [m.__dict__ for m in messages],
                "options": {"temperature": 0.1, "num_predict": max_tokens,
                            **({"num_thread": self.num_thread} if self.num_thread else {})}}
        if output_format is not None:
            body["format"] = output_format
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(f"{self.base_url}/api/chat", json=body)
                r.raise_for_status()
                return r.json()["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise ProviderError(f"ollama: {exc}") from exc

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                response = await c.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                target = self.model if ":" in self.model.rsplit("/", 1)[-1] else f"{self.model}:latest"
                return any(item.get("name") == target for item in response.json().get("models", []))
        except (httpx.HTTPError, ValueError, AttributeError):
            return False


class OpenAICompatibleProvider(LLMProvider):
    name = "openai_compatible"

    def __init__(self, model: str, base_url: str, api_key: str, timeout: float = 60.0) -> None:
        self.model, self.base_url, self.api_key, self.timeout = model, base_url.rstrip("/"), api_key, timeout

    async def complete(self, messages: list[Message], json_mode: bool = False, max_tokens: int = 1200) -> str:
        body: dict = {"model": self.model, "messages": [m.__dict__ for m in messages], "temperature": 0.1,
                      "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(f"{self.base_url}/chat/completions", json=body,
                                 headers={"Authorization": f"Bearer {self.api_key}"})
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise ProviderError(f"openai_compatible: {type(exc).__name__}") from exc


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, model: str, api_key: str, base_url: str = "https://api.anthropic.com", timeout: float = 60.0) -> None:
        self.model, self.api_key, self.base_url, self.timeout = model, api_key, base_url.rstrip("/"), timeout

    async def complete(self, messages: list[Message], json_mode: bool = False, max_tokens: int = 1200) -> str:
        system = "\n".join(m.content for m in messages if m.role == "system")
        msgs = [m.__dict__ for m in messages if m.role != "system"]
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(f"{self.base_url}/v1/messages", json={
                    "model": self.model, "max_tokens": max_tokens, "system": system, "messages": msgs, "temperature": 0.1},
                    headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01"})
                r.raise_for_status()
                return "".join(b.get("text", "") for b in r.json()["content"])
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise ProviderError(f"anthropic: {type(exc).__name__}") from exc
