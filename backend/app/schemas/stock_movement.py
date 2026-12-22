from typing import Literal

from pydantic import model_validator

from .base import Document, Timestamp, Units


class StockMovement(Document):
    product_id: str
    movement_type: Literal["IN", "OUT"]
    quantity: Units
    movement_date: Timestamp
    reference_type: Literal["opening", "purchase_order", "return", "order", "damage", "adjustment"]
    reference_id: str | None = None

    @model_validator(mode="after")
    def check_reference(self):
        if self.reference_type != "adjustment":
            expected = "OUT" if self.reference_type in {"order", "damage"} else "IN"
            if self.movement_type != expected:
                raise ValueError(f"{self.reference_type} requires {expected}")
        if self.reference_type in {"order", "purchase_order", "return"} and not self.reference_id:
            raise ValueError("An order or purchase order reference is required")
        return self
