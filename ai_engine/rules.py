"""Deterministic, evidence-driven diagnoser.

Used (a) when no LLM is configured or the LLM is unavailable (graceful degradation) and
(b) in tests. It only ever cites evidence that exists and never claims more than
"medium" confidence. Output is labelled ``deterministic-rules`` everywhere.
"""

from __future__ import annotations

import re

from ai_engine.context import IncidentContext
from ai_engine.schemas import Confidence, DiagnosisReport, RootCause
from rag_engine.generation.context import EvidenceItem

_RETRY = re.compile(r"timeout|timed out|etimedout|econnreset|retry|retries|connection refused", re.I)
_OOM = re.compile(r"out of memory|oomkilled|oom-kill|killed process|cannot allocate", re.I)
_DISK = re.compile(r"no space left|enospc|disk full|quota", re.I)


def _ids(items: list[EvidenceItem], kind: str, pred=lambda e: True) -> list[str]:
    return [e.id for e in items if e.kind == kind and pred(e)]


def diagnose(ctx: IncidentContext, evidence: list[EvidenceItem]) -> DiagnosisReport:
    metrics = {m["metric"] for m in ctx.affected_metrics} or {
        k for k, v in ctx.metric_summary.items() if v.get("peak", 0) and v.get("baseline") is not None}
    causes: list[RootCause] = []
    m_ids = {e.title.split()[0].lower(): e.id for e in evidence if e.kind == "metric"}
    proc = sorted(ctx.processes, key=lambda p: p.get("cpu_percent") or 0, reverse=True)
    top_cpu = proc[0] if proc and (proc[0].get("cpu_percent") or 0) >= 50 else None
    " ".join(str(s.get("sample", "")) for s in ctx.log_signatures)
    p_ids = _ids(evidence, "process")
    l_retry = _ids(evidence, "log", lambda e: bool(_RETRY.search(e.content)))
    l_oom = _ids(evidence, "log", lambda e: bool(_OOM.search(e.content)))
    l_disk = _ids(evidence, "log", lambda e: bool(_DISK.search(e.content)))
    docs = _ids(evidence, "document")
    hist = _ids(evidence, "incident")

    def conf(*groups: list[str]) -> Confidence:
        return "medium" if sum(1 for g in groups if g) >= 2 else "low"

    def m_ref(k: str) -> list[str]:
        v = m_ids.get(k)
        return [v] if v else []

    if "cpu" in metrics:
        sup = m_ref("cpu") + (p_ids[:1] if top_cpu else [])
        if top_cpu:
            causes.append(RootCause(cause=f"Process '{top_cpu['name']}' (pid {top_cpu['pid']}) is consuming "
                                    f"{top_cpu['cpu_percent']:.0f}% CPU — possible runaway work or legitimate load increase",
                                    supporting_evidence=sup, confidence=conf(m_ref("cpu"), p_ids[:1])))
        if "network" in metrics:
            causes.append(RootCause(cause="Increased request volume (CPU rising together with network traffic)",
                                    supporting_evidence=m_ref("cpu") + m_ref("network"),
                                    confidence="medium"))
        if l_retry:
            causes.append(RootCause(cause="Retry/timeout loop observed in logs may be amplifying CPU load",
                                    supporting_evidence=m_ref("cpu") + l_retry[:2], confidence="medium"))
        if not causes:
            causes.append(RootCause(cause="CPU utilization anomaly without an identified dominant process",
                                    supporting_evidence=m_ref("cpu"), confidence="low"))
    if "memory" in metrics:
        causes.append(RootCause(cause="Memory growth consistent with a leak or new memory-intensive workload",
                                supporting_evidence=m_ref("memory") + l_oom[:2],
                                confidence=conf(m_ref("memory"), l_oom)))
    if "disk" in metrics:
        causes.append(RootCause(cause="Rapid disk usage growth (e.g. logs, database WAL, temporary files)",
                                supporting_evidence=m_ref("disk") + l_disk[:2],
                                confidence=conf(m_ref("disk"), l_disk)))
    if "network" in metrics and "cpu" not in metrics:
        causes.append(RootCause(cause="Network throughput surge (traffic spike, bulk transfer or client retry storm)",
                                supporting_evidence=m_ref("network") + l_retry[:2],
                                confidence=conf(m_ref("network"), l_retry)))
    if "telemetry_gap" in metrics:
        causes.append(RootCause(cause="Telemetry gap: the agent or host may be unreachable, overloaded or restarting",
                                supporting_evidence=m_ref("telemetry_gap"), confidence="low"))
    for c in causes:
        c.supporting_evidence = [s for s in c.supporting_evidence if s]
        if hist and c.confidence == "low":
            c.supporting_evidence += hist[:1]

    symptoms = [f"{k.upper()} {v.get('baseline', 0):.1f} → peak {v.get('peak', 0):.1f} (baseline → peak)"
                for k, v in ctx.metric_summary.items() if k in metrics or not metrics][:6]
    missing = []
    if not ctx.log_signatures:
        missing.append("No application logs correlated with the incident window")
    if not ctx.processes:
        missing.append("No process snapshot available for the incident window")
    if not ctx.impacted_services:
        missing.append("No declared service dependencies for this server")
    steps = ["Confirm the anomaly on the metric charts for the incident window",
             "Check recent deployments or configuration changes before the detection time"]
    if top_cpu:
        steps.append(f"Inspect process '{top_cpu['name']}' (pid {top_cpu['pid']}): owner, start time, recent restarts")
    if "memory" in metrics:
        steps.append("Sample process RSS over time to find the growing process; check kernel log for OOM kills")
    if "disk" in metrics:
        steps.append("Run `df -h` / `df -i` and `du` to locate growth; check log rotation and database WAL")
    if "network" in metrics:
        steps.append("Break down connections by remote address; check client retry behaviour")
    steps += [f"Review documentation [{d}]" for d in docs[:2]]
    return DiagnosisReport(
        incident_summary=(f"{ctx.title if ctx.hostname in ctx.title else f'{ctx.title} on {ctx.hostname}'}. Detected anomalies in: {', '.join(sorted(metrics)) or 'unknown'}."
                          f"{' (simulated data)' if ctx.is_simulated else ''}"),
        observed_symptoms=symptoms + [f"Log signature ({s['severity']}) x{s['count']}: {s['sample'][:120]}"
                                      for s in ctx.log_signatures[:3]],
        potential_root_causes=causes[:5],
        affected_services=ctx.impacted_services,
        recommended_investigation_steps=steps,
        recommended_actions=["Apply mitigation only after confirming the hypothesis (e.g. scale out, roll back, restart a confirmed faulty service)",
                             "Record the confirmed root cause in the resolution notes so it is added to the knowledge base"],
        source_citations=docs[:4],
        missing_information=missing,
        uncertainty=("Generated by deterministic rules from detected metrics, process and log evidence; no language model "
                     "was used. Hypotheses are not confirmed root causes." + (" " + "; ".join(missing) if missing else "")),
        requires_human_review=True,
    )
