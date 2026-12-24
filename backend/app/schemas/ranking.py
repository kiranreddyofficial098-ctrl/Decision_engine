"""Ranking intent is data. Only registered handlers choose actual fields."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Ranking(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    entity: str
    metric: str
    direction: Literal["ascending", "descending"]
    limit: int = Field(strict=True)
    within: str | None = None

    @model_validator(mode="after")
    def check(self):
        if not self.entity or not self.metric or self.limit < 1 or self.within == self.entity:
            raise ValueError("Invalid ranking entity, metric, count or scope")
        return self

    @property
    def ascending(self):
        return self.direction == "ascending"


class RankingContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    entity: str
    metrics: dict[str, str]
    identity: str
    maximum: int = Field(gt=0)

    def validate_rank(self, rank):
        if rank.entity != self.entity or rank.metric not in self.metrics or rank.limit > self.maximum:
            raise ValueError(f"Expected {self.entity} by {list(self.metrics)}, limit 1 to {self.maximum}")

    def sort(self, rows, rank):
        self.validate_rank(rank)
        column = self.metrics[rank.metric]
        sign = 1 if rank.ascending else -1
        return sorted(rows, key=lambda row: (sign * row[column], row[self.identity]))[:rank.limit]
