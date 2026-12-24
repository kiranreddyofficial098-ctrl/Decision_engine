from datetime import date, datetime, time, timedelta
from decimal import Decimal

from pydantic import Field, model_validator

from app.agents.base import Contract
from app.schemas.ranking import Ranking

START = date(2025, 12, 1)
END = date(2026, 11, 30)


class FilterError(ValueError):
    """A user-facing filter could not be resolved safely."""


class Query(Contract):
    products: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    start_date: date = START
    end_date: date = END
    customer: str | None = None
    supplier: str | None = None
    region: str | None = None
    ranking: Ranking | None = None
    regions: tuple[str, ...] = ()
    monthly: bool = False

    @model_validator(mode="after")
    def validate_period(self):
        if not START <= self.start_date <= self.end_date <= END:
            raise FilterError("Choose a date range within the business snapshot.")
        return self

    @property
    def period(self):
        return {"$gte": datetime.combine(self.start_date, time.min),
                "$lt": datetime.combine(self.end_date + timedelta(days=1), time.min)}


class Row(Contract):
    product: str | None = None
    product_id: str | None = None
    brand: str | None = None
    category: str | None = None
    month: str | None = None
    region: str | None = None
    customer: str | None = None
    order_id: str | None = None
    date: str | None = None
    units: int | None = None
    revenue: Decimal | None = None
    cost: Decimal | None = None
    profit: Decimal | None = None
    price: Decimal | None = None
    stock: int | None = None
    reorder: int | None = None
    safety: int | None = None
    maximum: int | None = None
    supplier: str | None = None
    lead_days: int | None = None
    status: str | None = None
    expected: str | None = None
    received: str | None = None
    movement: str | None = None
    reference: str | None = None


class Table(Contract):
    ranking: Ranking | None = None
    rows: tuple[Row, ...] = Field(max_length=600)
    truncated: bool = False
    scope: str


def table(rows, scope, ranking=None):
    return Table(ranking=ranking, rows=rows[:600], truncated=len(rows) > 600, scope=scope)
