from collections.abc import Callable
from typing import Literal
from app.schemas.conditions import Measure
from app.schemas.ranking import RankingContract

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True,
                              str_min_length=1, revalidate_instances="always")


class Capability(Contract):
    name: str
    description: str = "Registered operation"
    pattern: str | None = None
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    measures: dict[str, Measure] = Field(default_factory=dict)
    ranking: RankingContract | None = None
    requires_ranking: bool = False
    requires_filters: tuple[str, ...] = ()
    requires_inputs: tuple[str, ...] = ()
    required_for: tuple[str, ...] = ()
    intents: tuple[str, ...] = ()

    # Public parameter -> shared identifier, export -> validated row column.
    inputs: dict[str, str] = Field(default_factory=dict)
    outputs: dict[str, str] = Field(default_factory=dict)
    filters: tuple[str, ...] = ()
    summarize: Callable | None = None
    permission: Literal["read", "write"] = "read"
    handler: Callable[[BaseModel], object] | None = None

    @model_validator(mode="after")
    def valid_constraints(self):
        if self.requires_ranking and not self.ranking:
            raise ValueError("Ranking-only capability needs a ranking contract")
        if not set(self.requires_inputs) <= self.inputs.keys() or not set(self.requires_filters) <= set(self.filters):
            raise ValueError("Declare all required inputs and filters")
        return self

    def validate_input(self, payload: dict) -> BaseModel:
        """Only read handlers may run until an approval service exists."""
        if self.permission != "read":
            raise PermissionError("Business writes are disabled")
        if self.handler is None:
            raise NotImplementedError(self.name)
        query = self.input_schema.model_validate(payload)
        if set(getattr(query, "filters", {})) - set(self.filters) - self.inputs.keys():
            raise ValueError("Unsupported department filters")
        for key in (*self.requires_inputs, *self.requires_filters):
            if not getattr(query, "filters", {}).get(key) and not getattr(query, key, None):
                raise ValueError(f"Missing required parameter {key}")
        rank = getattr(query, "ranking", None)
        if self.requires_ranking and rank is None:
            raise ValueError("This capability requires a ranking")
        if rank is not None:
            if not self.ranking:
                raise ValueError("This capability cannot rank results")
            self.ranking.validate_rank(rank)
        return query

    def invoke(self, payload: dict) -> BaseModel:
        query = self.validate_input(payload)
        result = self.handler(query)
        return self.output_schema.model_validate(result)


class Agent(Contract):
    name: str
    department: str
    description: str
    guidance: str = ""
    refine_selection: Callable | None = None
    capabilities: tuple[Capability, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_capabilities(self):
        if len({c.name for c in self.capabilities}) != len(self.capabilities):
            raise ValueError("Duplicate capability name")
        return self
