from .base import Count, Document


class Supplier(Document):
    name: str
    lead_time_days: Count
