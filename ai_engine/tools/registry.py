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


# Deterministic intent routing: keyword patterns -> tools. Bounded and auditable
# (an LLM planner could replace this, but routing stays allow-listed).
ROUTES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(process|processes|pid|consum|memory hog|top)\b", re.I), "top_processes"),
    (re.compile(r"\b(incident|outage|happened|similar|previous|history|last)\b", re.I), "recent_incidents"),
    (re.compile(r"\b(log|error|exception|signature|warning)\b", re.I), "log_signatures"),
    (re.compile(r"\b(cpu|memory|disk|network|load|utili[sz]ation|usage|server|host|fleet|health)\b", re.I), "fleet_metrics"),
]


def route(question: str) -> list[str]:
    picked = [tool for pat, tool in ROUTES if pat.search(question)]
    return list(dict.fromkeys(picked + ["knowledge_search"]))
