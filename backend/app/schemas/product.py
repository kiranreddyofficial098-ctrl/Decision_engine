from .base import Document, Money


class Product(Document):
    name: str
    brand: str
    category: str
    supplier_id: str
    selling_price: Money
    cost_price: Money
