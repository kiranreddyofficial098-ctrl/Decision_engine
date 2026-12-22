"""Check the standard demonstration snapshot, not arbitrary live business data."""
from collections import Counter
from datetime import timedelta

from app.schemas.customer import Customer
from app.schemas.inventory import Inventory
from app.schemas.order import Order
from app.schemas.product import Product
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.stock_movement import StockMovement
from app.schemas.supplier import Supplier
from scripts.generate_data import MONTHS

MODELS = dict(suppliers=Supplier, customers=Customer, products=Product, orders=Order,
              purchase_orders=PurchaseOrder, stock_movements=StockMovement, inventory=Inventory)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(data):
    rows = {}
    for name, model in MODELS.items():
        records = [model.model_validate(x) for x in data[name]]
        rows[name] = {r.id: r for r in records}
        check(len(records) == len(rows[name]), f"Duplicate ID in {name}")
    for name, size in dict(products=50, suppliers=10, customers=200, inventory=50, orders=3000).items():
        check(len(rows[name]) == size, f"Wrong count in {name}")

    products = rows["products"]
    for p in products.values():
        check(p.supplier_id in rows["suppliers"], p.id)
    by_product = {r.product_id: r for r in rows["inventory"].values()}
    check(by_product.keys() == products.keys(), "Incomplete inventory")
    expected, actual, sales, incoming = Counter(), Counter(), Counter(), Counter()
    months = Counter()
    for order in rows["orders"].values():
        check(order.customer_id in rows["customers"] and order.status == "Delivered", order.id)
        month = order.order_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        months[month] += 1
        for item in order.items:
            p = products[item.product_id]
            check(item.product_name == p.name and item.unit_cost == p.cost_price
                  and item.unit_price == p.selling_price, order.id)
            sales[p.id, month] += item.quantity
            expected["order", order.id, p.id, order.order_date, item.quantity] += 1
    check(set(months) == set(MONTHS) and months[MONTHS[-2]] == 350, "Unexpected sales months")

    for po in rows["purchase_orders"].values():
        supplier = rows["suppliers"][po.supplier_id]
        check(po.expected_date == po.order_date + timedelta(days=supplier.lead_time_days), po.id)
        for item in po.items:
            p = products[item.product_id]
            check(p.supplier_id == supplier.id and item.unit_cost == p.cost_price, po.id)
            if po.received_date:
                expected["purchase_order", po.id, p.id, po.received_date, item.quantity] += 1
            elif po.status in ("Ordered", "In Transit"):
                incoming[p.id] += item.quantity

    stock, latest, openings = Counter(), {}, Counter()
    for event in sorted(rows["stock_movements"].values(), key=lambda x: x.movement_date):
        pid = event.product_id
        check(pid in products, event.id)
        if event.reference_type == "opening":
            check(event.movement_date == MONTHS[0] and event.reference_id is None, event.id)
            openings[pid] += 1
        else:
            actual[event.reference_type, event.reference_id, pid, event.movement_date, event.quantity] += 1
        stock[pid] += event.quantity if event.movement_type == "IN" else -event.quantity
        check(stock[pid] >= 0, f"Negative stock at {event.id}")
        latest[pid] = event.movement_date
    check(actual == expected, "Stock movements disagree with sales or receipts")
    for pid, inv in by_product.items():
        check(openings[pid] == 1 and stock[pid] == inv.current_stock
              and latest[pid] == inv.last_updated, f"Inventory mismatch for {pid}")

    for pid, direction in [("PRD001", -1), ("PRD002", 1), ("PRD003", 0)]:
        units = [sales[pid, m] for m in MONTHS]
        check(all((b > a) - (b < a) == direction for a, b in zip(units, units[1:])), pid)
    check(stock["PRD001"] > by_product["PRD001"].max_stock_level, "Missing excess stock")
    risk = "PRD002"
    lead = rows["suppliers"][products[risk].supplier_id].lead_time_days
    check(stock[risk] <= by_product[risk].safety_stock and not incoming[risk]
          and sales[risk, MONTHS[-1]] * lead > stock[risk] * 30, "Missing stockout risk")
    check(stock["PRD004"] <= by_product["PRD004"].reorder_level < stock["PRD004"] + incoming["PRD004"],
          "Missing pending replenishment")
    return {name: [r.to_mongo() for r in records.values()] for name, records in rows.items()}


def verify_database(db):
    from scripts.generate_data import generate

    stored = validate({name: list(db[name].find()) for name in MODELS})
    expected = validate(generate())
    for name, records in stored.items():
        check({r["_id"]: r for r in records} == {r["_id"]: r for r in expected[name]},
              f"Stored {name} differs from standard seed")
        print(name, len(records))
    print("Snapshot, references, movements and scenarios verified.")


if __name__ == "__main__":
    from app.database.connection import get_database
    verify_database(get_database())
