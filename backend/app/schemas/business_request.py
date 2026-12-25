from datetime import date
from graphlib import TopologicalSorter
from app.schemas.conditions import Condition, validate_conditions
from app.schemas.ranking import Ranking, explicit_groups
from app.schemas.research import START, END
from app.schemas.operations import Dimension, OperationStep, infer_steps, validate_steps
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from app.agents.registry import registry



class DepartmentFilter(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str
    values: list[str]

    @model_validator(mode="after")
    def validate_values(self):
        if not self.name or not 1 <= len(self.values) <= 500 or not all(self.values):
            raise ValueError("Provide a filter name and non-empty values")
        return self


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
    population: Literal["independent", "subset", "uncertain"] = "uncertain"
    filters: list[DepartmentFilter] = Field(default_factory=list)
    conditions: list[Condition] = Field(default_factory=list)
    rankings: list[Ranking] = Field(default_factory=list)
    totals_by: list[list[Dimension]] = Field(default_factory=list)
    operations: list[OperationStep] = Field(default_factory=list)
    write_action: Literal["purchase_order", "unsupported"] | None = None
    order_quantity: int | None = None
    monthly: bool = False
    start_date: str | None
    end_date: str | None
    clarification_question: str | None

    @model_validator(mode="before")
    @classmethod
    def distinguish_groups(cls, data):
        """Recover explicit per-group scopes before checking the ranked-parent graph."""
        if not isinstance(data, dict) or data.get("operations") or not isinstance(data.get("rankings"), (list, tuple)):
            return data
        text = str(data.get("objective", "")).lower()
        available = registry.rankers()
        selected = {item["entity"] for item in data["rankings"]
                    if isinstance(item, dict) and isinstance(item.get("entity"), str)}
        grouped = {item["entity"]: item.get("per") for item in data["rankings"]
                   if isinstance(item, dict) and isinstance(item.get("entity"), str) and item.get("per")}
        ranks = []
        for item in data["rankings"]:
            if isinstance(item, dict) and isinstance(item.get("entity"), str) and item["entity"] in available:
                contract = available[item["entity"]][1].ranking
                groups = explicit_groups(text, contract.groups)
                parent = item.get("within")
                if (isinstance(parent, str) and parent in grouped and parent in contract.groups
                        and item.get("per") in (None, grouped[parent])):
                    item = dict(item, per=parent)
                if len(groups) == 1:
                    group = next(iter(groups))
                    if item.get("within") in (None, group) and item.get("per") in (None, group):
                        item = dict(item, per=group, within=group if group in selected else None)
            ranks.append(item)
        return dict(data, rankings=ranks)

    @property
    def condition_metrics(self):
        return {name for item in self.conditions for name in (item.metric, item.reference_metric) if name}

    def ranking_for(self, entity):
        return next((spec for spec in self.rankings if spec.entity == entity), None)

    @model_validator(mode="after")
    def validate_plan_input(self):
        available = registry.rankers()
        if self.conditions:
            measures = registry.measures()
            validate_conditions(self.conditions, measures)
            if self.intent == "write":
                raise ValueError("Conditions cannot authorize writes")
            for agent in registry.discover(registry.departments):
                if any(self.condition_metrics.intersection(c.measures) for c in agent.capabilities):
                    if agent.department not in self.departments:
                        self.departments.append(agent.department)
            if self.intent == "report":
                self.intent = "analysis"
            if any(measures[key].method == "trend" for key in self.condition_metrics):
                self.monthly = True
        if not self.operations and not self.clarification_question:
            self.operations = infer_steps(self)
        if self.operations:
            validate_steps(self, available)
            from app.agents.operations import prepare
            prepare(self)
        elif not self.clarification_question:
            self.validate_rankings(available)
        return self.validate_scope()

    def validate_rankings(self, available):
        entities = {spec.entity for spec in self.rankings}
        if len(entities) != len(self.rankings):
            raise ValueError("Specify only one ranking per entity")
        for index, spec in enumerate(self.rankings):
            if spec.entity not in available or (spec.within is not None and spec.within not in entities):
                field = "entity" if spec.entity not in available else "within"
                raise PydanticCustomError("unknown_rank", f"Unknown ranking or parent. Available: {registry.ranking_help()}",
                                          {"repair_paths": (("rankings",index,field),)})
            contract = available[spec.entity][1].ranking
            try:
                contract.validate_rank(spec)
            except ValueError as exc:
                paths = []
                if spec.metric not in contract.metrics:
                    paths.append(("rankings",index,"metric"))
                if spec.limit > contract.maximum:
                    paths.append(("rankings",index,"limit"))
                if not paths:
                    raise
                raise PydanticCustomError("invalid_rank", str(exc), {"repair_paths":paths}) from exc
        for index, rank in enumerate(self.rankings):
            parent = self.ranking_for(rank.within)
            if parent and parent.per:
                contract = available[rank.entity][1].ranking
                if not contract.nested_groups or parent.entity not in contract.groups or parent.per not in contract.groups:
                    self.clarification_question = f"I cannot preserve those groups for {rank.entity}. Which single group should I rank?"
                elif not rank.per:
                    self.rankings[index] = rank.model_copy(update={"per": parent.entity})
        TopologicalSorter({s.entity: [s.within] if s.within else [] for s in self.rankings}).prepare()

    def validate_scope(self):
        if not self.objective or self.clarification_question == "":
            fields = [(key,) for key in ("objective","clarification_question") if getattr(self,key)==""]
            raise PydanticCustomError("blank_field","Empty objective or question",{"repair_paths":fields})
        if not set(self.departments).issubset(registry.departments):
            raise ValueError("Unknown department")
        keys = {f.name for f in self.filters}
        if len(keys) != len(self.filters) or not keys <= registry.filters(self.departments):
            raise ValueError("Use unique filters supported by the selected departments")
        if self.intent in ("unsupported", "unrelated"):
            if self.clarification_question:
                raise ValueError("Unsupported requests cannot need clarification")
        elif not self.departments and not self.clarification_question:
            raise ValueError("Missing department")
        if self.start_date is not None or self.end_date is not None:
            if not (self.start_date and self.end_date):
                missing = [(key,) for key in ("start_date","end_date") if not getattr(self,key)]
                raise PydanticCustomError("missing_date","Both dates required",{"repair_paths":missing})
            dates = []
            invalid = []
            for key in ("start_date","end_date"):
                try:
                    parsed = date.fromisoformat(getattr(self,key))
                except ValueError:
                    invalid.append((key,))
                    continue
                dates.append(parsed)
                if not START <= parsed <= END:
                    invalid.append((key,))
            if invalid:
                raise PydanticCustomError("invalid_date","Invalid reporting range",{"repair_paths":invalid})
            if dates[0] > dates[1]:
                raise ValueError("Invalid reporting range")
        return self
