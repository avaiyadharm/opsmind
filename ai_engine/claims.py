"""Validate extractive claims against the exact evidence provided to the model."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rag_engine.generation.context import EvidenceItem

CURRENT_KINDS = {"metric", "process", "log", "dependency"}
OBSERVATION_KIND = {"observation": CURRENT_KINDS, "history": {"incident"}, "documentation": {"document"}}


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    claim: str = Field(min_length=3, max_length=400)
    claim_type: Literal["observation", "history", "documentation", "hypothesis"]
    supporting_evidence_ids: list[str] = Field(min_length=1, max_length=4)
    contradictory_evidence_ids: list[str] = Field(default_factory=list, max_length=4)


class ProposedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    claims: list[Claim] = Field(max_length=12)


def verify_claims(answer: ProposedAnswer, evidence: list[EvidenceItem]) -> tuple[list[str], list[dict]]:
    sources = {item.id: item for item in evidence}
    lines: list[str] = []
    checks: list[dict] = []
    for claim in answer.claims:
        kind = claim.claim_type
        support_ids = list(dict.fromkeys(claim.supporting_evidence_ids))
        all_ids = set(support_ids + claim.contradictory_evidence_ids)
        if not all_ids <= sources.keys():
            checks.append({"type": kind, "status": "rejected", "reason": "unknown_evidence"})
            continue
        supported = [sources[key] for key in support_ids]
        if kind == "hypothesis":
            if not any(item.kind in CURRENT_KINDS for item in supported):
                checks.append({"type": kind, "status": "rejected", "reason": "current_evidence_required"})
                continue
            status = "unverified"
            text = f"Unverified hypothesis — {claim.claim}"
        else:
            allowed_kinds = OBSERVATION_KIND[kind]
            quote = " ".join(claim.claim.split())
            matched = [item.id for item in supported if item.kind in allowed_kinds
                       and quote in " ".join(f"{item.title} {item.content}".split())]
            if matched != support_ids:
                checks.append({"type": kind, "status": "rejected", "reason": "quotation_or_source_type_mismatch"})
                continue
            status = "source_excerpt"
            label = {"observation": "Telemetry excerpt", "history": "Past incident excerpt",
                     "documentation": "Documentation excerpt"}[kind]
            text = f"{label} — {claim.claim}"
        refs = " ".join(f"[{key}]" for key in support_ids)
        contradictions = " ".join(f"[{key}]" for key in dict.fromkeys(claim.contradictory_evidence_ids))
        # Render model/source text as text, including bracket-shaped fake references.
        escaped = text.translate(str.maketrans("[]<>`", "［］‹›'"))
        line = f"- {escaped} {refs}"
        if contradictions:
            line += f" · Possible counterevidence {contradictions}"
        lines.append(line)
        checks.append({"type": kind, "status": status, "supporting_evidence_ids": support_ids,
                       "contradictory_evidence_ids": claim.contradictory_evidence_ids})
    return lines, checks
