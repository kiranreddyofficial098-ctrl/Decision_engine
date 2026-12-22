from .base import Document


class Customer(Document):
    name: str
    city: str
    state: str
    region: str
