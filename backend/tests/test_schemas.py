import unittest

from bson import BSON, Decimal128
from pydantic import ValidationError

from app.schemas.customer import Customer
from app.schemas.inventory import Inventory
from app.schemas.order import Order
from app.schemas.product import Product
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.stock_movement import StockMovement
from app.schemas.supplier import Supplier

DATE = "2026-01-01T00:00:00Z"
ITEM = dict(product_id="P1", quantity=3, unit_cost="1.25")
SALE = dict(**ITEM, product_name="Cable", unit_price="2.10")
SAMPLES = {
    Customer: dict(_id="C1", name="Asha", city="Chennai", state="Tamil Nadu", region="South"),
    Supplier: dict(_id="S1", name="Apex", lead_time_days=5),
    Product: dict(_id="P1", name="Cable", category="Accessories", brand="Anker",
                  supplier_id="S1", selling_price="2.10", cost_price="1.25"),
    Order: dict(_id="O1", customer_id="C1", order_date=DATE, status="Shipped",
                total_amount="6.30", items=[SALE]),
    PurchaseOrder: dict(_id="PO1", supplier_id="S1", order_date=DATE, expected_date=DATE,
                        status="Ordered", items=[ITEM]),
    Inventory: dict(_id="I1", product_id="P1", current_stock=55, safety_stock=5,
                    reorder_level=10, max_stock_level=50, last_updated=DATE),
    StockMovement: dict(_id="M1", product_id="P1", movement_type="OUT", quantity=3,
                        movement_date=DATE, reference_type="order", reference_id="O1"),
}


class SchemaTests(unittest.TestCase):
    def test_bson_round_trip(self):
        for model, data in SAMPLES.items():
            with self.subTest(model=model):
                record = model.model_validate(data)
                stored = BSON.encode(record.to_mongo()).decode()
                self.assertEqual(stored["_id"], record.id)
                self.assertEqual(model.model_validate(stored), record)

    def test_money(self):
        stored = Order(**SAMPLES[Order]).to_mongo()
        self.assertEqual(stored["items"][0]["unit_price"], Decimal128("2.10"))
        self.assertEqual(stored["total_amount"], Decimal128("6.30"))

    def test_invalid_documents(self):
        for model, change in [
            (Customer, {"name": " "}), (Supplier, {"lead_time_days": -1}),
            (Product, {"cost_price": "0.001"}), (Product, {"selling_price": -1}),
            (Order, {"total_amount": 6}), (Order, {"items": []}),
            (Order, {"status": "Unknown"}), (Order, {"items": [dict(SALE, quantity=True)]}),
            (PurchaseOrder, {"expected_date": "2025-01-01T00:00:00Z"}),
            (PurchaseOrder, {"status": "Received"}), (PurchaseOrder, {"received_date": DATE}),
            (Inventory, {"current_stock": -1}), (Inventory, {"safety_stock": 12}),
            (Inventory, {"max_stock_level": 9}), (StockMovement, {"quantity": 0}),
            (StockMovement, {"reference_id": None}), (StockMovement, {"movement_type": "IN"}),
        ]:
            with self.subTest(model=model, change=change), self.assertRaises(ValidationError):
                model.model_validate(SAMPLES[model] | change)
