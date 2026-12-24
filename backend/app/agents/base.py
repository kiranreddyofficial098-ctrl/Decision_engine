from collections.abc import Callable
from typing import Literal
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
    ranking: RankingContract | None = None
    exports_product_ids: bool = False
    exports_regions: bool = False
    accepts_regions: bool = False
    exports_categories: bool = False
    accepts_categories: bool = False
    permission: Literal["read", "write"] = "read"
    handler: Callable[[BaseModel], object] | None = None

    def invoke(self, payload: dict) -> BaseModel:
        """Only read handlers may run until an approval service exists."""
        if self.permission != "read":
            raise PermissionError("Business writes are disabled")
        if self.handler is None:
            raise NotImplementedError(self.name)
        query = self.input_schema.model_validate(payload)
        rank = getattr(query, "ranking", None)
        if rank is not None:
            if not self.ranking:
                raise ValueError("This capability cannot rank results")
            self.ranking.validate_rank(rank)
        result = self.handler(query)
        return self.output_schema.model_validate(result)


class Agent(Contract):
    name: str
    department: str
    description: str
    capabilities: tuple[Capability, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_capabilities(self):
        if len({c.name for c in self.capabilities}) != len(self.capabilities):
            raise ValueError("Duplicate capability name")
        return self
