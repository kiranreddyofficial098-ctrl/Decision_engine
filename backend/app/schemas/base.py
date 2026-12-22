from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated

from bson import Decimal128
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field


def utc(value: datetime) -> datetime:
    # PyMongo returns naive UTC dates by default.
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


Timestamp = Annotated[datetime, AfterValidator(utc)]
Units = Annotated[int, Field(strict=True, gt=0)]
Count = Annotated[int, Field(strict=True, ge=0)]
Money = Annotated[
    Decimal,
    Field(ge=0, max_digits=18, decimal_places=2, allow_inf_nan=False),
    BeforeValidator(lambda v: v.to_decimal() if isinstance(v, Decimal128) else v),
]


def bson_value(value):
    if isinstance(value, Decimal):
        return Decimal128(value)
    if isinstance(value, list):
        return [bson_value(item) for item in value]
    if isinstance(value, dict):
        return {key: bson_value(item) for key, item in value.items()}
    return value


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)


class Document(Record):
    id: str = Field(alias="_id")

    def to_mongo(self) -> dict:
        return bson_value(self.model_dump(by_alias=True))
