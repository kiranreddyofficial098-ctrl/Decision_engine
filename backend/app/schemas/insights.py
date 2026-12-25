from typing import Literal
from pydantic import Field
from app.agents.base import Contract
from app.schemas.research import Table


class SharedInput(Contract):
    instruction: str
    upstream: dict[str, dict]
    tools: dict[str, str] = Field(default_factory=dict)
    template_methods: tuple[str, ...] = ()
    product_sources: dict[str, str] | None = None


class ReportEvidence(Table):
    catalogue_view: Literal["products", "categories"] | None = None
    operation_step: int | None = None
    extremes: tuple[tuple[Literal["max", "min"], Literal["profit", "revenue", "units"]], ...] = ()
    capability: str
    region: str | None = None
    categories: list[str]


class Finding(Contract):
    finding_id: str
    product_id: str | None = None
    subject: str
    kind: str
    severity: Literal["normal", "medium", "high"]
    evidence: dict[str, int | float | str]
    sources: list[str]
    capability: str | None = None
    report: ReportEvidence | None = None
    calculation: str | None = None


class Interpretation(Contract):
    finding_id: str
    explanation: str


class Analysis(Contract):
    methods: list[str]
    findings: list[Finding]
    interpretations: list[Interpretation] = Field(default_factory=list)
    interpretation_status: Literal["not_requested", "complete", "partial", "unavailable"] = "not_requested"
    limitations: list[str]
    period: str


class Recommendation(Contract):
    action: Literal["reorder_product", "review_clearance", "review_demand", "check_supply", "review_margin"]
    product_id: str
    product: str
    priority: Literal["medium", "high"]
    quantity: int | None = Field(default=None, gt=0)
    supporting_findings: list[str]
    reason: str
    requires_approval: bool


class Decision(Contract):
    supporting_results: list[Finding] = Field(default_factory=list)
    period: str | None = None
    recommendations: list[Recommendation]
    limitations: list[str]
    basis: str
