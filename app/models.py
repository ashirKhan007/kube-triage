from typing import Any, Literal

from pydantic import BaseModel, Field

Severity = Literal["critical", "warning", "info"]


class Incident(BaseModel):
    """Everything known about one failing pod."""

    namespace: str = "default"
    pod: str = Field(min_length=1)
    status: dict[str, Any] = Field(default_factory=dict, description="The pod's .status object")
    events: list[str] = Field(default_factory=list, max_length=200)
    logs: str = Field(default="", max_length=200_000)


class Finding(BaseModel):
    rule: str
    severity: Severity
    summary: str
    evidence: str
    suggestions: list[str]


class Diagnosis(BaseModel):
    namespace: str
    pod: str
    findings: list[Finding]
    ai_summary: str | None = None
    ai_status: Literal["ok", "disabled", "failed"] = "disabled"
