from typing import Literal

from pydantic import Field, model_validator

from .base import Document, Money, Record, Timestamp, Units


class PurchaseItem(Record):
    product_id: str
    quantity: Units
    unit_cost: Money


class PurchaseOrder(Document):
    supplier_id: str
    order_date: Timestamp
    expected_date: Timestamp
    received_date: Timestamp | None = None
    status: Literal["Ordered", "In Transit", "Received", "Cancelled"]
    items: list[PurchaseItem] = Field(min_length=1)

    @model_validator(mode="after")
    def check_delivery(self):
        if self.expected_date < self.order_date:
            raise ValueError("Expected delivery cannot precede purchase")
        if (self.status == "Received") != (self.received_date is not None):
            raise ValueError("Only received purchases require a received_date")
        if self.received_date and self.received_date < self.order_date:
            raise ValueError("Receipt cannot precede purchase")
        return self
