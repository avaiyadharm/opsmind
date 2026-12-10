"""Controlled agentic diagnostic workflow (custom bounded state machine).

Nodes ("agents") and their data dependencies:

    monitoring_analysis ─┐
    log_analysis ────────┼─▶ diagnosis ─▶ verification ─▶ report
    dependency_analysis ─┤        ▲             │
    knowledge_retrieval ─┘        └── retry ◀───┘ (at most max_iterations, only if nothing verified)

* Order comes from a topological sort of the declared dependencies (stdlib graphlib).
* Every node has a timeout; the whole run has a deadline and a context-token budget.
* All tools are read-only callables supplied by the backend; there is no tool that can
  execute commands, change configuration or call external services on its own.
* Every node appends to ``state.trace`` for auditability (shown in the UI).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from graphlib import TopologicalSorter
from typing import Any

log = logging.getLogger("opsmind.ai.workflow")

NodeFn = Callable[["WorkflowState"], Awaitable[None]]


@dataclass
class WorkflowState:
    data: dict[str, Any] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)
    iteration: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class Node:
    name: str
    fn: NodeFn
    depends_on: tuple[str, ...] = ()
    timeout: float = 30.0
    required: bool = False  # if a required node fails the workflow stops


class Workflow:
    def __init__(self, nodes: list[Node], deadline_seconds: float = 120.0, max_iterations: int = 2,
                 retry_from: str | None = None, retry_until: str | None = None,
                 should_retry: Callable[[WorkflowState], bool] | None = None) -> None:
        self.nodes = {n.name: n for n in nodes}
        self.deadline = deadline_seconds
        self.max_iterations = max_iterations
        self.retry_from, self.retry_until, self.should_retry = retry_from, retry_until, should_retry
        self.order = list(TopologicalSorter({n.name: set(n.depends_on) for n in nodes}).static_order())

    async def _run_node(self, node: Node, state: WorkflowState, remaining: float) -> bool:
        t0 = time.perf_counter()
        status, note = "ok", ""
        try:
            await asyncio.wait_for(node.fn(state), timeout=min(node.timeout, max(remaining, 0.1)))
        except TimeoutError:
            status, note = "timeout", f"exceeded {node.timeout}s"
        except Exception as exc:  # error recovery: record and continue with partial state
            status, note = "error", f"{type(exc).__name__}: {exc}"[:300]
            log.warning("workflow node %s failed: %s", node.name, note)
        state.trace.append({"node": node.name, "iteration": state.iteration, "status": status,
                            "duration_ms": round((time.perf_counter() - t0) * 1e3, 1), "note": note or
                            state.data.get(f"_note_{node.name}", "")})
        if status != "ok":
            state.errors.append(f"{node.name}: {status}")
        return status == "ok" or not node.required

    async def run(self, state: WorkflowState) -> WorkflowState:
        start = time.monotonic()
        idx = 0
        while idx < len(self.order):
            name = self.order[idx]
            remaining = self.deadline - (time.monotonic() - start)
            if remaining <= 0:
                state.errors.append("deadline exceeded")
                state.trace.append({"node": name, "iteration": state.iteration, "status": "skipped",
                                    "duration_ms": 0, "note": "workflow deadline exceeded"})
                idx += 1
                continue
            ok = await self._run_node(self.nodes[name], state, remaining)
            if not ok:
                break
            if (name == self.retry_until and self.should_retry and self.retry_from is not None
                    and state.iteration + 1 < self.max_iterations and self.should_retry(state)):
                state.iteration += 1
                idx = self.order.index(self.retry_from)  # bounded loop back
                continue
            idx += 1
        return state
