"""Structured diagnosis schema (validated with Pydantic).

``confidence`` is a *qualitative label* produced by the model or rules — it is NOT a
calibrated probability, and the UI states this explicitly.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

Confidence = Literal["low", "medium", "high"]


class RootCause(BaseModel):
    cause: str = Field(min_length=3, max_length=500)
    supporting_evidence: list[str] = Field(default_factory=list)  # evidence ids, e.g. "M1", "L2", "D3"
    contradictory_evidence: list[str] = Field(default_factory=list)
    confidence: Confidence = "low"
    verified: bool = False  # set by the verification step, never by the model


class DiagnosisReport(BaseModel):
    incident_summary: str = Field(max_length=2000)
    observed_symptoms: list[str] = Field(default_factory=list)
    potential_root_causes: list[RootCause] = Field(default_factory=list)
    affected_services: list[str] = Field(default_factory=list)
    recommended_investigation_steps: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
    source_citations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    uncertainty: str = ""
    requires_human_review: bool = True

    @field_validator("requires_human_review")
    @classmethod
    def _always_review(cls, v: bool) -> bool:
        return True  # advisory only: a human must always review

    @field_validator("observed_symptoms", "recommended_investigation_steps", "recommended_actions",
                     "missing_information", "affected_services", "source_citations")
    @classmethod
    def _trim(cls, v: list[str]) -> list[str]:
        return [str(x)[:600] for x in v][:15]
