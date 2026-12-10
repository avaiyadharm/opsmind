"""Conversational assistant grounded in telemetry + knowledge base."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from ai_engine.prompts.templates import SYSTEM_ASSISTANT
from ai_engine.providers.base import LLMProvider, Message
from ai_engine.tools.registry import ToolRegistry, route
from rag_engine.generation.context import EvidenceItem, build_context

log = logging.getLogger("opsmind.ai.assistant")


_CITE = re.compile(r"\[([MPLHDS]\d+)\]")


def check_citations(text: str, evidence_ids: set[str]) -> tuple[str, dict]:
    """Post-check an LLM answer: cited ids must exist; an answer that cites nothing (while evidence
    was available) is labelled as unverified rather than silently trusted."""
    cited = _CITE.findall(text)
    unknown = sorted({c for c in cited if c not in evidence_ids})
    for u in unknown:
        text = text.replace(f"[{u}]", f"[{u}?]")
    note = ""
    if evidence_ids and not cited:
        note = ("\n\n> ⚠️ The model did not cite any evidence for this answer; treat it as unverified and check "
                "the sources listed below.")
    elif unknown:
        note = f"\n\n> ⚠️ Removed trust from citations to evidence that does not exist: {', '.join(unknown)}."
    return text + note, {"cited": len(cited), "unknown_citations": unknown, "uncited_answer": bool(evidence_ids and not cited)}


@dataclass
class AssistantAnswer:
    answer: str
    evidence: list[EvidenceItem]
    tools_used: list[str]
    model_name: str
    insufficient_evidence: bool
    trace: list[dict] = field(default_factory=list)


class Assistant:
    def __init__(self, provider: LLMProvider | None, tools: ToolRegistry, context_budget: int = 2500) -> None:
        self.provider, self.tools, self.budget = provider, tools, context_budget

    async def _gather(self, question: str, server_id: str | None) -> tuple[list[EvidenceItem], list[str], list[dict]]:
        evidence: list[EvidenceItem] = []
        used, trace = [], []
        for name in route(question)[: self.tools.max_calls]:
            kwargs = {"query": question} if name in ("knowledge_search", "log_signatures") else {}
            if server_id and name in ("top_processes", "fleet_metrics"):
                kwargs["server_id"] = server_id
            try:
                items = await self.tools.call(name, **kwargs)
                trace.append({"tool": name, "status": "ok", "items": len(items)})
            except Exception as exc:
                trace.append({"tool": name, "status": "error", "error": type(exc).__name__})
                continue
            used.append(name)
            evidence.extend(items)
        # renumber ids per kind so citations are unique and short
        counters: dict[str, int] = {}
        prefix = {"metric": "M", "process": "P", "log": "L", "incident": "H", "document": "D", "dependency": "S"}
        for e in evidence:
            p = prefix.get(e.kind, "E")
            counters[p] = counters.get(p, 0) + 1
            e.id = f"{p}{counters[p]}"
        return evidence, used, trace

    def _rules_answer(self, question: str, ev: list[EvidenceItem]) -> str:
        if not ev:
            return ("**Insufficient evidence.** I could not find telemetry, incidents, logs or documentation relevant to "
                    "this question. Try naming a server, a time range, or an error message.")
        lines = ["Here is the evidence I found (deterministic mode — no language model configured, so this is a "
                 "structured summary rather than a synthesised answer):", ""]
        for kind, title in (("metric", "Telemetry"), ("process", "Processes"), ("incident", "Incidents"),
                            ("log", "Log signatures"), ("document", "Documentation")):
            group = [e for e in ev if e.kind == kind]
            if group:
                lines.append(f"**{title}**")
                lines += [f"- {e.title}: {e.content[:220].strip()} [{e.id}]" for e in group[:5]]
                lines.append("")
        return "\n".join(lines).strip()

    async def ask(self, question: str, history: list[dict] | None = None, server_id: str | None = None) -> AssistantAnswer:
        ev, used, trace = await self._gather(question, server_id)
        block, included = build_context(ev, self.budget)
        insufficient = not any(e.kind != "document" for e in included) and not included
        if self.provider is None:
            return AssistantAnswer(self._rules_answer(question, included), included, used, "deterministic-rules", insufficient, trace)
        msgs = [Message("system", SYSTEM_ASSISTANT)]
        for h in (history or [])[-6:]:
            if h.get("role") in ("user", "assistant"):
                msgs.append(Message(h["role"], str(h.get("content", ""))[:2000]))
        msgs.append(Message("user", f"Evidence:\n{block or '(no evidence found)'}\n\nQuestion: {question}"))
        try:
            text = await self.provider.complete(msgs, max_tokens=900)
            text, check = check_citations(text, {e.id for e in included})
            trace.append({"tool": "citation_check", "status": "ok", **check})
            return AssistantAnswer(text, included, used, self.provider.label, insufficient, trace)
        except Exception as exc:
            log.warning("assistant LLM failed: %s", exc)
            trace.append({"tool": "llm", "status": "error", "error": type(exc).__name__})
            return AssistantAnswer("_The language model is unavailable; showing retrieved evidence instead._\n\n"
                                   + self._rules_answer(question, included), included, used, "deterministic-rules",
                                   insufficient, trace)

    async def stream(self, answer: AssistantAnswer, chunk: int = 24) -> AsyncIterator[str]:
        """Chunked delivery for the UI (providers are called non-streaming for robustness)."""
        for i in range(0, len(answer.answer), chunk):
            yield answer.answer[i:i + chunk]
