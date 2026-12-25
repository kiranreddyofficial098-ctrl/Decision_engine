"""Ranking intent is data. Only registered handlers choose actual fields."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError


def explicit_groups(text, groups):
    """Match registered dimensions, including plural references to selected groups."""
    found = set()
    for key in groups:
        noun = key.replace("_", " ")
        plural = noun[:-1] + "ies" if noun.endswith("y") else noun + "s"
        if re.search(r"\b(?:each|every|per)\s+(?:of\s+)?(?:(?:those|these|the|selected|ranked|top|bottom|highest|lowest|best|worst|selling|performing|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+)*"
                     rf"(?:{re.escape(noun)}|{re.escape(plural)})\b", text, re.I):
            found.add(key)
    return found


class Ranking(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    entity: str
    metric: str
    direction: Literal["ascending", "descending"]
    limit: int = Field(strict=True)
    within: str | None = None
    per: str | None = None

    @model_validator(mode="after")
    def check(self):
        if self.per and self.within and self.per != self.within:
            raise ValueError("Grouped dependent rankings must group by the selected parent")
        invalid = [(key,) for key in ("entity","metric") if not getattr(self,key)]
        if self.limit < 1:
            invalid.append(("limit",))
        if self.within == self.entity:
            invalid.append(("within",))
        if invalid:
            raise PydanticCustomError("invalid_ranking","Invalid ranking entity, metric, count or scope",
                                      {"repair_paths":invalid})
        return self

    @property
    def ascending(self):
        return self.direction == "ascending"


class RankingContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    entity: str
    filter_field: str | None = None
    metrics: dict[str, str]
    identity: str
    maximum: int = Field(gt=0)
    default_metric: str | None = None
    groups: tuple[str, ...] = ()
    nested_groups: bool = False

    @model_validator(mode="after")
    def validate_default(self):
        if self.default_metric is not None and self.default_metric not in self.metrics:
            raise ValueError("Default ranking metric must be registered")
        return self

    def validate_rank(self, rank):
        if rank.per is not None and rank.per not in self.groups:
            raise ValueError(f"Supported grouping dimensions for {self.entity}: {self.groups}")
        if rank.entity != self.entity or rank.metric not in self.metrics or rank.limit > self.maximum:
            raise ValueError(f"Expected {self.entity} by {list(self.metrics)}, limit 1 to {self.maximum}")

    def sort(self, rows, rank):
        self.validate_rank(rank)
        column = self.metrics[rank.metric]
        sign = 1 if rank.ascending else -1
        return sorted(rows, key=lambda row: (sign * row[column], row[self.identity]))[:rank.limit]
