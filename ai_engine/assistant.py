"""Conversational assistant grounded in telemetry + knowledge base."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from ai_engine.claims import ProposedAnswer, verify_claims
from ai_engine.prompts.templates import SYSTEM_ASSISTANT, SYSTEM_CONVERSATION, SYSTEM_GENERAL
from ai_engine.providers.base import LLMProvider, Message
from ai_engine.tools.registry import ToolRegistry, metric_key, ranked_metric, route
from rag_engine.generation.context import EvidenceItem, build_context

log = logging.getLogger("opsmind.ai.assistant")


_CITE = re.compile(r"\[([MPLHDS]\d+)\]")


class ConversationTurn(BaseModel):
    mode: Literal["general", "clarify", "operational", "knowledge", "mixed"]
    answer: str = Field(default="", max_length=4000)
    tool: Literal["fleet_metrics", "top_processes", "recent_incidents", "log_signatures", "knowledge_search"] | None = None
    query: str | None = Field(default=None, max_length=500)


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
    mode: str = "operational"
    fallback_reason: str | None = None


class Assistant:
    def __init__(self, provider: LLMProvider | None, tools: ToolRegistry, context_budget: int = 2500, provider_deadline: float = 26) -> None:
        self.provider, self.tools, self.budget = provider, tools, context_budget
        self.provider_deadline = provider_deadline

    async def _gather(self, question: str, server_id: str | None, selected_tool: str | None = None) -> tuple[list[EvidenceItem], list[str], list[dict]]:
        evidence: list[EvidenceItem] = []
        used, trace = [], []
        for name in ([selected_tool] if selected_tool else route(question))[: self.tools.max_calls]:
            kwargs = {"query": question} if "query" in self.tools.tools[name].params else {}
            if server_id and name in ("top_processes", "fleet_metrics", "recent_incidents", "log_signatures"):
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

    @staticmethod
    def _explicit_tool(question: str) -> str | None:
        """Fast-path explicit data requests. Semantic interpretation handles the rest."""
        if re.search(r"\b(runbooks?|documentation|knowledge base)\b", question, re.I):
            return "knowledge_search"
        if re.search(r"\b(what happened|latest incident|recent incidents)\b", question, re.I):
            return "recent_incidents"
        tool = route(question)[0]
        if tool in {"recent_incidents", "log_signatures", "top_processes"} and re.search(
            r"\b(show|list|which|recent|latest|my|our)\b", question, re.I
        ):
            return tool
        if tool == "fleet_metrics" and (
            ranked_metric(question)
            or re.search(r"\b(current|latest|our|monitored|online|offline|average)\b", question, re.I)
        ):
            return tool
        return None

    def _rules_answer(self, question: str, ev: list[EvidenceItem]) -> str:
        if not ev:
            return ("**Insufficient evidence.** I could not find telemetry, incidents, logs or documentation relevant to "
                    "this question. Try naming a server, a time range, or an error message.")
        tool = route(question)[0]
        metric = metric_key(question)
        if tool == "fleet_metrics" and metric and len(ev) == 1 and ev[0].kind == "metric":
            first = ev[0]
            value = re.search(rf"\b{metric}=([^ ]+)", first.content)
            if value and not value[1].startswith("n/a"):
                label = {"net_recv": "network receive rate", "cpu": "CPU usage"}.get(metric, f"{metric} usage")
                if first.title.startswith("Average across "):
                    return f"**{value[1]}** {label}. {first.title} [{first.id}]."
                return f"**{first.title}** reported **{value[1]}** {label} in its latest observation [{first.id}]."
            if "that server" in question.casefold():
                return f"{first.title} has no recorded value for the requested metric [{first.id}]."
        headings = {"recent_incidents": "Matching recorded incidents (up to six):",
                    "top_processes": "Top processes from available snapshots:",
                    "log_signatures": "Recorded warning and error signatures:",
                    "knowledge_search": "Relevant documentation excerpts:"}
        lines = [headings.get(tool, "Latest recorded telemetry:"), ""]
        for kind, title in (("metric", "Telemetry"), ("process", "Processes"), ("incident", "Incidents"),
                            ("log", "Log signatures"), ("dependency", "Dependencies"), ("document", "Documentation")):
            group = [e for e in ev if e.kind == kind]
            if group:
                lines.append(f"**{title}**")
                lines += [f"- {e.title}: {e.content[:220].strip()} [{e.id}]" for e in group[:5]]
                lines.append("")
        return "\n".join(lines).strip()

    async def ask(self, question: str, history: list[dict] | None = None, server_id: str | None = None) -> AssistantAnswer:
        previous = [
            {"role": h["role"], "content": h.get("content", "")[:900]}
            for h in (history or [])[-8:] if h.get("role") in {"user", "assistant"}
        ]
        tool = self._explicit_tool(question)
        mode = "knowledge" if tool == "knowledge_search" else "operational"
        plan_query = question
        explanation = ""
        followup = re.search(r"\b(that server|its (?:cpu|memory|disk|network))\b", question, re.I)
        if tool is None and not followup:
            if self.provider is None:
                return AssistantAnswer("General conversation requires an available language model. You can still ask "
                                       "for a fleet ranking, recent incidents, or a runbook.", [], [],
                                       "deterministic-rules", False, mode="general", fallback_reason="provider_disabled")
            try:
                context = Message("user", json.dumps({"history": previous, "question": question}, ensure_ascii=False))
                requires_routing = re.search(
                    r"\b(hosts?|servers?|machines?|fleet|incident|runbook|logs?|telemetry|monitored|our|my|backlog)\b",
                    question, re.I,
                )
                async with asyncio.timeout(self.provider_deadline):
                    if not requires_routing:
                        answer = (await self.provider.complete(
                            [Message("system", SYSTEM_GENERAL), context], max_tokens=140
                        )).strip()
                        if not answer or len(answer) > 4000 or _CITE.search(answer):
                            raise ValueError("Invalid general answer")
                        return AssistantAnswer(answer, [], [], self.provider.label, False, mode="general")
                    raw = await self.provider.complete_structured(
                        [Message("system", SYSTEM_CONVERSATION), context],
                        ConversationTurn.model_json_schema(), max_tokens=180,
                    )
                if len(raw) > 8000:
                    raise ValueError("Conversation response exceeds limit")
                turn = ConversationTurn.model_validate_json(raw)
                if (turn.mode == "general" and re.search(r"\b(which|my|our|monitored)\b", question, re.I)
                        and re.search(r"\b(hosts?|servers?|machines?|fleet)\b", question, re.I)
                        and "fleet_metrics" in self.tools.tools
                        and (metric := ranked_metric(turn.query or "") or ranked_metric(turn.answer))):
                    # A small model may label an explicit operational ranking as general.
                    # Extract only a supported metric and discard the generated prose.
                    metric_name = "network" if metric == "net_recv" else metric
                    turn = ConversationTurn(mode="operational", tool="fleet_metrics", query=f"highest {metric_name} usage")
                mode = turn.mode
                if mode in {"general", "clarify"}:
                    if not turn.answer.strip() or _CITE.search(turn.answer):
                        raise ValueError("Invalid general answer")
                    return AssistantAnswer(turn.answer, [], [], self.provider.label, False, mode=mode)
                if turn.tool is None or turn.tool not in self.tools.tools:
                    raise ValueError("Unsupported evidence tool")
                if (mode == "knowledge") != (turn.tool == "knowledge_search") and mode != "mixed":
                    raise ValueError("Evidence tool does not match response mode")
                tool = turn.tool
                plan_query = turn.query or question
                if mode == "mixed" and turn.answer.strip() and not _CITE.search(turn.answer):
                    explanation = "### General explanation\n" + turn.answer + "\n\n### Operational evidence\n"
            except Exception as exc:
                log.warning("Assistant conversation failed (%s)", type(exc).__name__)
                return AssistantAnswer("The model could not answer this question. Try again, or ask for a specific "
                                       "metric, incident, or runbook.", [], [], "deterministic-rules", False,
                                       mode="general", fallback_reason=type(exc).__name__)

        lookup = plan_query
        if followup and not server_id:
            previous_rank = next((ranked_metric(h.get("content", "")) for h in reversed(history or [])
                                  if h.get("role") == "user" and ranked_metric(h.get("content", ""))), None)
            if not previous_rank:
                return AssistantAnswer("Which server do you mean? Select a server or first ask which server leads on a metric.",
                                       [], [], "deterministic-rules", True)
            lookup = f"Highest {previous_rank.replace('net_recv', 'network')} usage"
        if tool is None or route(lookup)[0] == tool:
            ev, used, trace = await self._gather(lookup, server_id)
        else:
            ev, used, trace = await self._gather(lookup, server_id, tool)
        block, included = build_context(ev, self.budget)
        insufficient = not included
        if (self.provider is None or insufficient or followup
                or (used and used[0] in {"fleet_metrics", "top_processes", "recent_incidents"})):
            prefix = "Using the current ranking from your earlier question. " if followup and lookup != question else ""
            return AssistantAnswer(explanation + prefix + self._rules_answer(lookup if not followup else question, included),
                                   included, used, self.provider.label if explanation and self.provider else "deterministic-rules",
                                   insufficient, trace, mode=mode,
                                   fallback_reason="evidence_unavailable" if insufficient else None)
        # Conversation history is user-controlled context and carries no evidence IDs.
        earlier_questions = [h["content"] for h in previous if h["role"] == "user"]
        msgs = [Message("system", SYSTEM_ASSISTANT),
                Message("user", f"Evidence:\n{block}\n\nEarlier questions:\n{earlier_questions}\n\nQuestion: {question}")]
        try:
            async with asyncio.timeout(min(12, self.provider_deadline)):
                raw = await self.provider.complete(msgs, json_mode=True, max_tokens=450)
            if len(raw) > 12_000:
                raise ValueError("Assistant response exceeds limit")
            lines, checks = verify_claims(ProposedAnswer.model_validate_json(raw), included)
            trace.append({"tool": "claim_check", "status": "ok", "claims": checks})
            if lines:
                return AssistantAnswer(explanation + "\n".join(lines), included, used, self.provider.label, False, trace, mode=mode)
            return AssistantAnswer("**Insufficient evidence for a supported answer.**\n\n"
                                   + self._rules_answer(question, included), included, used, "deterministic-rules", True, trace, mode=mode, fallback_reason="claims_unverified")
        except Exception as exc:
            log.warning("Assistant generation or validation failed (%s)", type(exc).__name__)
            trace.append({"tool": "llm", "status": "error", "error": type(exc).__name__})
            return AssistantAnswer("_The language model is unavailable; showing retrieved evidence instead._\n\n"
                                   + self._rules_answer(question, included), included, used, "deterministic-rules",
                                   insufficient, trace, mode=mode, fallback_reason=type(exc).__name__)

    async def stream(self, answer: AssistantAnswer, chunk: int = 24) -> AsyncIterator[str]:
        """Chunked delivery for the UI (providers are called non-streaming for robustness)."""
        for i in range(0, len(answer.answer), chunk):
            yield answer.answer[i:i + chunk]
