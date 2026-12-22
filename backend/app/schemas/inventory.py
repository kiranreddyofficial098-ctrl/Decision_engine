from pydantic import model_validator

from .base import Count, Document, Timestamp


class Inventory(Document):
    product_id: str
    current_stock: Count
    reorder_level: Count
    safety_stock: Count
    max_stock_level: Count
    last_updated: Timestamp

    @model_validator(mode="after")
    def check_thresholds(self):
        if not self.safety_stock <= self.reorder_level <= self.max_stock_level:
            raise ValueError("Expected safety_stock <= reorder_level <= max_stock_level")
        return self
