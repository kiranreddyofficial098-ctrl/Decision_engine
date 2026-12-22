from typing import Literal

from pydantic import Field, model_validator

from .base import Document, Money, Record, Timestamp, Units


class OrderItem(Record):
    product_id: str
    product_name: str
    quantity: Units
    unit_price: Money
    unit_cost: Money


class Order(Document):
    customer_id: str
    order_date: Timestamp
    status: Literal["Pending", "Shipped", "Delivered", "Cancelled", "Returned"]
    total_amount: Money
    items: list[OrderItem] = Field(min_length=1)

    @model_validator(mode="after")
    def check_total(self):
        if self.total_amount != sum(item.unit_price * item.quantity for item in self.items):
            raise ValueError("Order total must equal the sum of line amounts")
        return self
