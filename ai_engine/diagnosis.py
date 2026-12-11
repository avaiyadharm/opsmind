"""Diagnosis engine: evidence -> (LLM or rules) -> validated, verified structured report."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from ai_engine.agents.workflow import Node, Workflow, WorkflowState
from ai_engine.context import IncidentContext
from ai_engine.prompts.templates import SYSTEM_DIAGNOSIS
from ai_engine.providers.base import LLMProvider, Message
from ai_engine.rules import diagnose as rules_diagnose
from ai_engine.schemas import DiagnosisReport
from rag_engine.generation.context import EvidenceItem, build_context
from rag_engine.pipeline import RetrievedChunk

log = logging.getLogger("opsmind.ai")
Retriever = Callable[[str], Awaitable[list[RetrievedChunk]]]


@dataclass
class DiagnosisResult:
    report: DiagnosisReport
    model_name: str
    evidence: list[EvidenceItem]
    trace: list[dict[str, Any]]
    used_fallback: bool


def extract_json(text: str) -> dict:
    """Tolerate code fences / prose around the JSON object."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in model output")
    return json.loads(text[start:end + 1])


LIST_FIELDS = ("observed_symptoms", "affected_services", "recommended_investigation_steps", "recommended_actions",
               "source_citations", "missing_information")
_ID_RE = re.compile(r"\b[MPLSHD]\d+\b")


def coerce_report(obj: dict) -> tuple[dict, list[str]]:
    """Repair common *type* slips of small models before schema validation, without inventing
    content: "" / None -> [], "text" -> ["text"], a bare cause string -> {"cause": ...},
    evidence given as one string -> the ids found in it, confidence casing. Returns the repaired
    object and a list of what was changed (recorded in the workflow trace)."""
    fixes: list[str] = []
    out = dict(obj)
    for f in LIST_FIELDS:
        v = out.get(f)
        if v is None or v == "":
            if f in out:
                out[f] = []
                fixes.append(f"{f}: empty value -> []")
        elif isinstance(v, str):
            out[f] = [v]
            fixes.append(f"{f}: string -> [string]")
        elif isinstance(v, list):
            out[f] = [x if isinstance(x, str) else json.dumps(x) for x in v]
    for f in ("incident_summary", "uncertainty"):
        if isinstance(out.get(f), list):
            out[f] = " ".join(map(str, out[f]))
            fixes.append(f"{f}: list -> text")
        elif out.get(f) is None and f in out:
            out[f] = ""
    causes = out.get("potential_root_causes")
    if isinstance(causes, dict):
        causes = [causes]
        fixes.append("potential_root_causes: object -> [object]")
    if isinstance(causes, list):
        fixed = []
        for c in causes:
            if isinstance(c, str):
                c = {"cause": c}
                fixes.append("root cause given as text -> object")
            if not isinstance(c, dict):
                continue
            c = dict(c)
            for k in ("supporting_evidence", "contradictory_evidence"):
                v = c.get(k)
                if isinstance(v, str):
                    c[k] = _ID_RE.findall(v)
                    fixes.append(f"{k}: string -> ids {c[k]}")
                elif v is None:
                    c[k] = []
            conf = c.get("confidence")
            if isinstance(conf, str) and conf.strip().lower() in ("low", "medium", "high") and conf != conf.strip().lower():
                c["confidence"] = conf.strip().lower()
                fixes.append("confidence casing")
            elif conf is not None and (not isinstance(conf, str) or conf.strip().lower() not in ("low", "medium", "high")):
                c["confidence"] = "low"  # numbers or unknown labels are not calibrated: never upgrade
                fixes.append(f"confidence {conf!r} -> 'low'")
            fixed.append(c)
        out["potential_root_causes"] = fixed
    return out, fixes


_STOP = frozenset("""a an the and or of to in on for is are was were be been being it its this that with as at by from
into not no but if then than so such via due after before during over under about can could may might will would
should possible possibly likely potential cause causes caused causing being has have had which who what when where
""".split())
_WORD = re.compile(r"[a-z0-9][a-z0-9_.\-]*[a-z0-9]|[a-z0-9]")
_VERSION = re.compile(r"\b\d+\.\d+(?:\.\d+)?\b")


def _content_words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP]


def _bigrams(text: str) -> set[tuple[str, str]]:
    w = _content_words(text)
    return set(zip(w, w[1:], strict=False))


def copied_from_documents(cause: str, observed_text: str, document_text: str) -> list[str]:
    """Specifics a cause shares with retrieved documents but NOT with the current incident's own
    evidence: content-word pairs and version numbers. Small LLMs tend to copy the root cause of a
    *past* incident report (e.g. "release 4.12", "replication slot") into the current diagnosis."""
    obs, docs = _bigrams(observed_text), _bigrams(document_text)
    cause_pairs = _bigrams(cause)
    copied = sorted(" ".join(b) for b in cause_pairs if b in docs and b not in obs)
    versions = [v for v in _VERSION.findall(cause) if v in document_text and v not in observed_text]
    if versions or (len(copied) >= 2 and len(copied) >= 0.25 * max(1, len(cause_pairs))):
        return versions + copied
    return []


def verify(report: DiagnosisReport, evidence: list[EvidenceItem], ctx: IncidentContext) -> list[str]:
    """Verification agent. Every cited id must exist; causes naming processes/services must refer to
    ones in the evidence; causes whose specifics come only from documentation (another incident)
    are downgraded; "high" needs two independent *observed* evidence types (documents don't count);
    and without a detected anomaly no cause may exceed "low"."""
    ids = {e.id for e in evidence}
    known_names = {str(p.get("name", "")).lower() for p in ctx.processes} | {s.lower() for s in
                   ctx.impacted_services + ctx.upstream_services} | {ctx.hostname.lower()}
    notes: list[str] = []
    observed_kinds = ("metric", "process", "log", "dependency")
    observed_text = " ".join([ctx.title, ctx.hostname, *(m.get("metric", "") for m in ctx.affected_metrics)]
                             + [f"{e.title} {e.content}" for e in evidence if e.kind in observed_kinds])
    document_text = " ".join(f"{e.title} {e.content}" for e in evidence if e.kind in ("document", "incident"))
    for rc in report.potential_root_causes:
        bad = [i for i in rc.supporting_evidence + rc.contradictory_evidence if i not in ids]
        if bad:
            notes.append(f"removed unknown evidence ids {bad} from '{rc.cause[:60]}'")
        rc.supporting_evidence = [i for i in rc.supporting_evidence if i in ids]
        rc.contradictory_evidence = [i for i in rc.contradictory_evidence if i in ids]
        quoted = {x.lower() for tup in re.findall(r"'([^']{2,64})'|\"([^\"]{2,64})\"", rc.cause) for x in tup if x}
        fabricated = [q for q in quoted if q not in known_names]
        copied = copied_from_documents(rc.cause, observed_text, document_text)
        kinds = {item.kind for item in evidence if item.id in rc.supporting_evidence}
        if not kinds.intersection(observed_kinds) or fabricated or copied:
            rc.confidence, rc.verified = "low", False
            if fabricated:
                notes.append(f"cause references names not in evidence: {fabricated}")
            if copied:
                notes.append(f"'{rc.cause[:50]}' repeats specifics found only in documentation, not in this "
                             f"incident's telemetry ({', '.join(copied[:4])})")
        else:
            rc.verified = True
            if rc.confidence == "high" and len(kinds & set(observed_kinds)) < 2:
                rc.confidence = "medium"
                notes.append(f"downgraded confidence for '{rc.cause[:50]}' (fewer than two observed evidence types)")
        if not ctx.affected_metrics and rc.confidence != "low":
            rc.confidence = "low"
            notes.append("no anomaly was detected: causes are speculative")
    if not ctx.affected_metrics:  # say it explicitly, whatever the model wrote
        msg = "No anomaly was detected by the anomaly engine for this window"
        if msg not in report.missing_information:
            report.missing_information.insert(0, msg)
        if "no anomaly" not in report.uncertainty.lower():
            report.uncertainty = ("No anomaly was detected; any cause listed is speculative. " + report.uncertainty).strip()
    doc_ids = {e.id: e.title for e in evidence if e.kind == "document"}
    report.source_citations = [f"[{c}] {doc_ids[c]}" if c in doc_ids else c for c in report.source_citations
                               if c in doc_ids or c in ids]
    if notes:
        report.uncertainty = (report.uncertainty + " Verification: " + "; ".join(notes))[:2000]
    return notes


class DiagnosisEngine:
    def __init__(self, provider: LLMProvider | None, retriever: Retriever | None = None,
                 context_budget: int = 3000, deadline_seconds: float = 120.0, hybrid_routing: bool = False) -> None:
        self.provider = provider
        self.retriever = retriever
        self.context_budget = context_budget
        self.deadline = deadline_seconds
        self.hybrid_routing = hybrid_routing

    # ---------------------------------------------------------------- nodes
    async def _monitoring(self, s: WorkflowState) -> None:
        ctx: IncidentContext = s.data["ctx"]
        items = []
        for i, (metric, v) in enumerate(ctx.metric_summary.items(), 1):
            items.append(EvidenceItem(f"M{i}", "metric", f"{metric} utilisation",
                                      f"{metric}: baseline={v.get('baseline')}, current={v.get('current')}, "
                                      f"peak={v.get('peak')}, unit={v.get('unit', '%')}", priority=0))
        if ctx.affected_metrics:
            items.append(EvidenceItem(f"M{len(items) + 1}", "metric", "anomaly detector output",
                                      f"anomaly score={ctx.anomaly_score}; contributing metrics="
                                      + ", ".join(f"{m['metric']} (deviation {m.get('deviation')})" for m in ctx.affected_metrics), 0))
        s.data["metric_evidence"] = items
        s.data["_note_monitoring_analysis"] = f"{len(items)} metric findings"

    async def _logs(self, s: WorkflowState) -> None:
        ctx: IncidentContext = s.data["ctx"]
        sigs = sorted(ctx.log_signatures, key=lambda x: ({"CRITICAL": 0, "ERROR": 1, "WARNING": 2}.get(x["severity"], 3), -x["count"]))
        s.data["log_evidence"] = [EvidenceItem(f"L{i}", "log", f"{x['severity']} signature {x['signature']}",
                                               f"count={x['count']} sample: {x['sample'][:400]}", 1)
                                  for i, x in enumerate(sigs[:6], 1)]
        s.data["_note_log_analysis"] = f"{len(sigs)} signatures, {len(s.data['log_evidence'])} used"

    async def _deps(self, s: WorkflowState) -> None:
        ctx: IncidentContext = s.data["ctx"]
        items = [EvidenceItem(f"P{i}", "process", f"process {p['name']}",
                              f"pid={p['pid']} cpu={p.get('cpu_percent')}% mem={p.get('memory_percent')}% "
                              f"threads={p.get('num_threads')} status={p.get('status')}", 1)
                 for i, p in enumerate(sorted(ctx.processes, key=lambda p: -(p.get("cpu_percent") or 0))[:5], 1)]
        if ctx.impacted_services or ctx.upstream_services:
            items.append(EvidenceItem("S1", "dependency", "service dependencies",
                                      f"services depending on this host (impact): {ctx.impacted_services or 'none'}; "
                                      f"upstream dependencies of this host: {ctx.upstream_services or 'none'}", 1))
        items += [EvidenceItem(f"H{i}", "incident", f"past incident: {h['title']}",
                               f"{h['title']} — resolution: {h.get('resolution_notes') or 'n/a'}", 2)
                  for i, h in enumerate(ctx.similar_incidents[:3], 1)]
        s.data["dep_evidence"] = items

    async def _retrieve(self, s: WorkflowState) -> None:
        ctx: IncidentContext = s.data["ctx"]
        if not self.retriever:
            s.data["doc_evidence"] = []
            return
        metrics = " ".join(m["metric"] for m in ctx.affected_metrics) or " ".join(ctx.metric_summary)
        query = f"{ctx.title}. high {metrics} usage. " + " ".join(x["sample"][:120] for x in ctx.log_signatures[:2])
        chunks = await self.retriever(query)
        s.data["doc_evidence"] = [EvidenceItem(f"D{i}", "document", c.citation(), c.chunk.text, 2)
                                  for i, c in enumerate(chunks, 1)]
        s.data["_note_knowledge_retrieval"] = f"{len(chunks)} chunks for query: {query[:80]}"

    async def _diagnose(self, s: WorkflowState) -> None:
        ctx: IncidentContext = s.data["ctx"]
        evidence = s.data.get("metric_evidence", []) + s.data.get("log_evidence", []) + \
            s.data.get("dep_evidence", []) + s.data.get("doc_evidence", [])
        block, included = build_context(evidence, self.context_budget)
        s.data["evidence"] = included
        if self.provider is None:
            s.data["report"], s.data["model"] = rules_diagnose(ctx, included), "deterministic-rules"
            return
        if self.hybrid_routing and len(ctx.affected_metrics) == 1 and len(ctx.impacted_services) <= 1:
            candidate = rules_diagnose(ctx, included)
            verify(candidate, included, ctx)
            observed = {item.id: item.kind for item in included if item.kind in {"metric", "process", "log"}}
            if len(candidate.potential_root_causes) == 1:
                cause = candidate.potential_root_causes[0]
                kinds = {observed[key] for key in cause.supporting_evidence if key in observed}
                if cause.verified and cause.confidence == "medium" and "metric" in kinds and len(kinds) >= 2:
                    s.data["report"], s.data["model"] = candidate, "deterministic-rules"
                    s.data["_note_diagnosis"] = "Rule route selected from two types of current evidence"
                    return
        feedback = s.data.get("verification_feedback")
        user = (f"Incident: {ctx.title}\nHost: {ctx.hostname}\nSeverity: {ctx.severity}\nDetected: {ctx.detected_at}\n"
                f"{'NOTE: data is SIMULATED.' if ctx.is_simulated else ''}\n\nEvidence:\n{block}\n\n"
                + (f"Your previous answer failed verification: {feedback}. Only cite existing evidence ids.\n" if feedback else "")
                + "Return the JSON report now.")
        try:
            raw = await self.provider.complete([Message("system", SYSTEM_DIAGNOSIS), Message("user", user)], json_mode=True)
            if len(raw) > 24_000:
                raise ValueError("Diagnosis response exceeds limit")
            repaired, fixes = coerce_report(extract_json(raw))
            s.data["report"] = DiagnosisReport.model_validate(repaired)
            s.data["model"] = self.provider.label
            if fixes:
                s.data["_note_diagnosis"] = "repaired model output: " + "; ".join(fixes)[:300]
        except (ValueError, ValidationError) as exc:
            log.warning("LLM output invalid (%s); using rules", type(exc).__name__)
            s.data["_note_diagnosis"] = f"LLM output invalid ({type(exc).__name__}); deterministic fallback"
            s.data["report"], s.data["model"], s.data["fallback"] = rules_diagnose(ctx, included), "deterministic-rules", True
        except Exception as exc:  # provider down / circuit open / timeout
            s.data["_note_diagnosis"] = f"LLM unavailable ({type(exc).__name__}); deterministic fallback"
            s.data["report"], s.data["model"], s.data["fallback"] = rules_diagnose(ctx, included), "deterministic-rules", True

    async def _verify(self, s: WorkflowState) -> None:
        notes = verify(s.data["report"], s.data["evidence"], s.data["ctx"])
        s.data["verification_feedback"] = "; ".join(notes)
        s.data["_note_verification"] = s.data["verification_feedback"] or "all claims reference existing evidence"

    async def _report(self, s: WorkflowState) -> None:
        r: DiagnosisReport = s.data["report"]
        r.requires_human_review = True
        if not r.potential_root_causes:
            r.uncertainty = (r.uncertainty + " No supported root-cause hypothesis could be formed from available evidence.").strip()

    def _should_retry(self, s: WorkflowState) -> bool:
        r: DiagnosisReport = s.data["report"]
        return s.data.get("model") != "deterministic-rules" and bool(r.potential_root_causes) and \
            not any(rc.verified for rc in r.potential_root_causes)

    async def run(self, ctx: IncidentContext) -> DiagnosisResult:
        wf = Workflow([
            Node("monitoring_analysis", self._monitoring, timeout=5),
            Node("log_analysis", self._logs, timeout=5),
            Node("dependency_analysis", self._deps, timeout=5),
            Node("knowledge_retrieval", self._retrieve, timeout=20),
            Node("diagnosis", self._diagnose, ("monitoring_analysis", "log_analysis", "dependency_analysis",
                                               "knowledge_retrieval"), timeout=self.deadline * 0.8, required=True),
            Node("verification", self._verify, ("diagnosis",), timeout=5, required=True),
            Node("report", self._report, ("verification",), timeout=5),
        ], deadline_seconds=self.deadline, max_iterations=2, retry_from="diagnosis", retry_until="verification",
            should_retry=self._should_retry)
        state = await wf.run(WorkflowState(data={"ctx": ctx}))
        if "report" not in state.data:  # diagnosis node timed out -> rules, still verified
            ev = state.data.get("metric_evidence", []) + state.data.get("log_evidence", []) + state.data.get("dep_evidence", [])
            state.data.update(report=rules_diagnose(ctx, ev), model="deterministic-rules", evidence=ev, fallback=True)
            verify(state.data["report"], ev, ctx)
        return DiagnosisResult(state.data["report"], state.data["model"], state.data.get("evidence", []), state.trace,
                               bool(state.data.get("fallback")))
