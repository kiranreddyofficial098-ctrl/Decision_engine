from datetime import date
from graphlib import TopologicalSorter
from app.schemas.ranking import Ranking
from app.schemas.research import START, END
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agents.registry import registry



class BusinessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    intent: Literal["report", "analysis", "recommendation", "write", "unsupported", "unrelated"]
    objective: str
    departments: list[str]
    metrics: list[str]
    products: list[str]
    categories: list[str]
    customer: str | None = None
    supplier: str | None = None
    region: str | None = None
    workflow_hint: str | None = None
    requires_dependency_planning: bool = False
    rankings: list[Ranking] = Field(default_factory=list)
    write_action: Literal["purchase_order", "unsupported"] | None = None
    order_quantity: int | None = None
    monthly: bool = False
    start_date: str | None
    end_date: str | None
    clarification_question: str | None

    def ranking_for(self, entity):
        return next((spec for spec in self.rankings if spec.entity == entity), None)

    @model_validator(mode="after")
    def validate_plan_input(self):
        available = registry.rankers()
        entities = {spec.entity for spec in self.rankings}
        if len(entities) != len(self.rankings):
            raise ValueError("Specify only one ranking per entity")
        for spec in self.rankings:
            if spec.entity not in available or (spec.within is not None and spec.within not in entities):
                raise ValueError(f"Unknown ranking or parent. Available: {registry.ranking_help()}")
            available[spec.entity][1].ranking.validate_rank(spec)
        TopologicalSorter({s.entity: [s.within] if s.within else [] for s in self.rankings}).prepare()
        if not self.objective or self.clarification_question == "":
            raise ValueError("Empty objective or question")
        if not set(self.departments).issubset(registry.departments):
            raise ValueError("Unknown department")
        if self.intent in ("unsupported", "unrelated"):
            if self.clarification_question:
                raise ValueError("Unsupported requests cannot need clarification")
        elif not self.departments and not self.clarification_question:
            raise ValueError("Missing department")
        if self.start_date is not None or self.end_date is not None:
            if not (self.start_date and self.end_date):
                raise ValueError("Both dates required")
            if not START <= date.fromisoformat(self.start_date) <= date.fromisoformat(self.end_date) <= END:
                raise ValueError("Invalid reporting range")
        return self
