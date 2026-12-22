"""Build the standard fixture in memory. No database access."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from random import Random

from scripts.catalogue import catalogue

MONTHS = [datetime(2025, 12, 1, tzinfo=timezone.utc)] + [
    datetime(2026, m, 1, tzinfo=timezone.utc) for m in range(1, 12)
]
CITIES = [
    ("Chennai", "Tamil Nadu", "South"), ("Mumbai", "Maharashtra", "West"),
    ("Kolkata", "West Bengal", "East"), ("Jaipur", "Rajasthan", "North"),
    ("Bengaluru", "Karnataka", "South"), ("Pune", "Maharashtra", "West"),
    ("Lucknow", "Uttar Pradesh", "North"), ("Patna", "Bihar", "East"),
]


def generate(seed=42):
    rng = Random(seed)
    suppliers = [
        dict(_id=f"SUP{i:03}", name=name + " Distribution", lead_time_days=days)
        for i, (name, days) in enumerate(zip(
            "Apex CircuitBay NovaLane PrismGrid PixelPort RiverVolt OrbitLink PeakWire SkyHub BlueRelay".split(),
            [6, 14, 9, 4, 7, 12, 5, 10, 8, 3], strict=True), 1)
    ]
    customers = []
    for i in range(200):
        city, state, region = rng.choice(CITIES)
        first = rng.choice("Asha Arjun Tara Mohan Ira Neha Aman Anil Maya Ravi Jyoti Kavya".split())
        last = rng.choice("Kapoor Rao Singh Das Nair Shah Kumar Gupta Bose Joshi Jain Mehta".split())
        customers.append(dict(_id=f"CUS{i+1:03}", name=f"{first} {last}",
                              city=city, state=state, region=region))

    products = {}
    for i, (category, name, price) in enumerate(catalogue()):
        pid = f"PRD{i+1:03}"
        products[pid] = dict(_id=pid, name=name, brand=name.split()[0], category=category,
                             supplier_id=suppliers[i % 10]["_id"], selling_price=price,
                             cost_price=price * rng.randint(65, 89) // 100)

    # Reserve three controlled trends. Other baskets vary in size and quantity.
    other = list(products)[3:]
    orders, demand = [], []
    for m, start in enumerate(MONTHS):
        demand.append(Counter())
        baskets = [[(pid, 1)] for pid, n in [
            ("PRD001", 14-m), ("PRD002", 5+2*m), ("PRD003", 7)
        ] for _ in range(n)]
        count = 350 if start.month == 10 else 200 if start.month in (1, 2) else 250
        while len(baskets) < count:
            picks = rng.sample(other, rng.choice([1, 1, 1, 2, 3]))
            baskets.append([(pid, rng.choice([1, 1, 1, 2])) for pid in picks])
        rng.shuffle(baskets)
        for j, basket in enumerate(baskets):
            items = []
            for pid, qty in basket:
                p = products[pid]
                demand[m][pid] += qty
                items.append(dict(product_id=pid, product_name=p["name"], quantity=qty,
                                  unit_price=p["selling_price"], unit_cost=p["cost_price"]))
            orders.append(dict(_id=f"ORD{len(orders)+1:05}", customer_id=rng.choice(customers)["_id"],
                               order_date=start + timedelta(minutes=480+j*110), status="Delivered",
                               items=items, total_amount=sum(x["quantity"]*x["unit_price"] for x in items)))

    purchases, movements, inventory = [], [], []

    def move(pid, date, qty, kind, ref=None):
        movements.append(dict(_id=f"MOV{len(movements)+1:05}", product_id=pid,
                              movement_date=date, quantity=qty, reference_type=kind,
                              reference_id=ref, movement_type="OUT" if kind == "order" else "IN"))

    for order in orders:
        for item in order["items"]:
            move(item["product_id"], order["order_date"], item["quantity"], "order", order["_id"])

    # Plan supplies from known synthetic demand. Deliver before the next quarter.
    for i, (pid, product) in enumerate(products.items()):
        supplier = suppliers[i % 10]
        lead = timedelta(days=supplier["lead_time_days"])
        quarterly = [sum(month[pid] for month in demand[q:q+3]) for q in range(0, 12, 3)]
        move(pid, MONTHS[0], quarterly[0]+10, "opening")
        target = {"PRD001": 80, "PRD002": 2, "PRD003": 18, "PRD004": 4}.get(pid, rng.randint(11, 30))
        for q in (1, 2, 3, 4):
            if q == 4 and pid != "PRD004":
                continue
            if q == 4:
                date = MONTHS[-1] + timedelta(days=29)
                received, qty = None, 25
            else:
                date = MONTHS[3*q-1] + timedelta(days=4)
                received = date + lead + timedelta(days=rng.choice([0, 0, 0, 2]))
                qty = quarterly[q] + (target-10 if q == 3 else 0)
            if qty <= 0:
                continue
            ref = f"PO{len(purchases)+1:05}"
            purchases.append(dict(_id=ref, supplier_id=product["supplier_id"], order_date=date,
                                  expected_date=date+lead, received_date=received,
                                  status="Received" if received else "In Transit",
                                  items=[dict(product_id=pid, quantity=qty, unit_cost=product["cost_price"])]))
            if received:
                move(pid, received, qty, "purchase_order", ref)

    movements.sort(key=lambda x: x["movement_date"])
    balances, latest = Counter(), {}
    for event in movements:
        pid = event["product_id"]
        balances[pid] += event["quantity"] * (1 if event["movement_type"] == "IN" else -1)
        latest[pid] = event["movement_date"]
    for i, pid in enumerate(products, 1):
        inventory.append(dict(_id=f"INV{i:03}", product_id=pid, current_stock=balances[pid],
                              safety_stock=3, reorder_level=10, max_stock_level=50, last_updated=latest[pid]))
    return dict(suppliers=suppliers, customers=customers, products=list(products.values()),
                orders=orders, purchase_orders=purchases, stock_movements=movements, inventory=inventory)
