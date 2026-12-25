"""Product comparisons. Only registered evidence keys can be read."""
from decimal import Decimal
import operator
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator
from pydantic_core import PydanticCustomError


class Measure(BaseModel):
    model_config = ConfigDict(frozen=True)
    key: str
    unit: str
    method: str | None = None
    aliases: tuple[str, ...] = ()


OPS = dict(gt=operator.gt, gte=operator.ge, lt=operator.lt, lte=operator.le, eq=operator.eq)


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)
    metric: str
    operator: Literal["gt", "gte", "lt", "lte", "eq"]
    value: float | None = None
    reference_metric: str | None = None

    @model_validator(mode="after")
    def operand(self):
        if (self.value is None) == (self.reference_metric is None):
            raise PydanticCustomError("condition_operand", "Supply exactly one value or reference_metric",
                                      {"repair_paths": (("value",), ("reference_metric",))})
        return self

    def matches(self, values):
        left = values.get(self.metric)
        right = values.get(self.reference_metric) if self.reference_metric else self.value
        if left is None or right is None:
            return False
        return OPS[self.operator](Decimal(str(left)), Decimal(str(right)))


def validate_conditions(conditions, measures):
    if len(conditions) > 16:
        raise ValueError("Conditions support up to 16 comparisons")
    # A strict edge inside a cycle (including numeric endpoints) is impossible.
    edges = {}
    def link(a, b, strict):
        edges[a, b] = strict or edges.get((a, b), False)

    for index, item in enumerate(conditions):
        left, right = item.metric, item.reference_metric
        if left not in measures or (right is not None and right not in measures):
            invalid = [("conditions", index, field) for field in ("metric","reference_metric")
                       if getattr(item,field) is not None and getattr(item,field) not in measures]
            raise PydanticCustomError("unknown_measure", f"Conditions require registered metrics: {sorted(measures)}",
                                      {"repair_paths": invalid})
        if right is not None and measures[left].unit != measures[right].unit:
            raise PydanticCustomError("incompatible_units", "Conditions require matching measurement units",
                                      {"repair_paths": (("conditions",index,"reference_metric"),
                                                        ("conditions",index,"value"))})
        if right is None:
            right = item.value
        if item.operator in ("lt", "lte", "eq"):
            link(left, right, item.operator == "lt")
        if item.operator in ("gt", "gte", "eq"):
            link(right, left, item.operator == "gt")
    nodes = {x for pair in edges for x in pair}
    numbers = sorted(x for x in nodes if not isinstance(x, str))
    for a, b in zip(numbers, numbers[1:]):
        link(a, b, True)
    for middle in nodes:
        for a in nodes:
            if (a, middle) in edges:
                for b in nodes:
                    if (middle, b) in edges:
                        link(a, b, edges[a, middle] or edges[middle, b])
    if any(edges.get((x, x)) for x in nodes):
        raise ValueError("Conditions contradict each other. Ask for clarification.")
