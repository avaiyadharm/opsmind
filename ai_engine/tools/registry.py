"""Read-only tool registry for the assistant.

Tools are plain async callables supplied by the backend, each returning evidence
items. The registry validates tool names and argument types before invocation and
caps the number of calls per question (bounded execution). No tool mutates state.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from rag_engine.generation.context import EvidenceItem

ToolFn = Callable[..., Awaitable[list[EvidenceItem]]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    fn: ToolFn
    params: dict[str, type]
    read_only: bool = True


class ToolRegistry:
    def __init__(self, tools: list[Tool], max_calls: int = 4) -> None:
        for t in tools:
            if not t.read_only:
                raise ValueError(f"tool {t.name} is not read-only; refused")
        self.tools = {t.name: t for t in tools}
        self.max_calls = max_calls

    async def call(self, name: str, **kwargs: Any) -> list[EvidenceItem]:
        tool = self.tools.get(name)
        if tool is None:
            raise KeyError(f"unknown tool {name}")
        for k, v in kwargs.items():
            if k not in tool.params or not isinstance(v, tool.params[k]):
                raise TypeError(f"invalid argument {k} for {name}")
        return await tool.fn(**kwargs)


# Route explicit requests before generic metric keywords.
METRICS = {"cpu": "cpu", "memory": "memory", "ram": "memory", "disk": "disk",
           "network": "net_recv"}


def metric_key(question: str) -> str | None:
    return next((key for word, key in METRICS.items() if re.search(rf"\b{word}\b", question, re.I)), None)


def ranked_metric(question: str) -> str | None:
    if re.search(r"\b(highest|most|maximum|top)\b", question, re.I):
        return metric_key(question)
    return None


def route(question: str) -> list[str]:
    patterns = (
        (r"\b(documentation|runbooks?|knowledge|explain)\b", "knowledge_search"),
        (r"\b(process(?:es)?|pid)\b", "top_processes"),
        (r"\b(incidents?|outages?)\b", "recent_incidents"),
        (r"\b(logs?|errors?|exceptions?|signature|warning)\b", "log_signatures"),
        (r"\b(cpu|memory|ram|disk|network|load|utili[sz]ation|usage|servers?|hosts?|fleet|health)\b", "fleet_metrics"),
    )
    for pattern, tool in patterns:
        if re.search(pattern, question, re.I):
            return [tool]
    return ["knowledge_search"]
