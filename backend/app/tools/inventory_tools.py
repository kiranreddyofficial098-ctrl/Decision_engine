from app.database.connection import get_database
from app.schemas.research import table
from app.tools.product_tools import products


def stock(q, level="all"):
    items = products(q)
    match = {"product_id": {"$in": list(items)}}
    if level == "low":
        match["$expr"] = {"$lte": ["$current_stock", "$reorder_level"]}
    elif level == "excess":
        match["$expr"] = {"$gt": ["$current_stock", "$max_stock_level"]}
    rows = []
    for x in get_database().inventory.find(match).sort("current_stock", 1):
        pid = x["product_id"]
        rows.append(dict(product=items[pid]["name"], product_id=pid, stock=x["current_stock"],
                         reorder=x["reorder_level"], safety=x["safety_stock"], maximum=x["max_stock_level"]))
    return table(rows, "Current inventory · 30 Nov 2026")


def suppliers(q):
    items = products(q)
    by_id = {s["_id"]: s for s in get_database().suppliers.find()}
    if q.ranking:
        from app.agents.inventory_agent import LEAD_RANK
        ids = {p["supplier_id"] for p in items.values()}
        rows = [dict(supplier=by_id[sid]["name"], lead_days=by_id[sid]["lead_time_days"]) for sid in ids]
        return table(LEAD_RANK.sort(rows, q.ranking), "Supplier lead times", q.ranking)
    rows = []
    for p in items.values():
        s = by_id[p["supplier_id"]]
        rows.append(dict(product_id=p["_id"], product=p["name"], supplier=s["name"], lead_days=s["lead_time_days"]))
    return table(rows, "Primary suppliers · expected lead time in days")


def purchases(q, incoming=False):
    items = products(q)
    match = {"items.product_id": {"$in": list(items)}}
    if incoming:
        match["status"] = {"$in": ["Ordered", "In Transit"]}
    else:
        match["order_date"] = q.period
    names = {s["_id"]: s["name"] for s in get_database().suppliers.find()}
    rows = []
    for po in get_database().purchase_orders.find(match).sort("order_date", -1).limit(601):
        for line in po["items"]:
            pid = line["product_id"]
            if pid in items:
                received = po.get("received_date")
                rows.append(dict(product_id=pid, product=items[pid]["name"], order_id=po["_id"], supplier=names.get(po["supplier_id"], po["supplier_id"]),
                                 date=po["order_date"].date().isoformat(), units=line["quantity"],
                                 cost=line["unit_cost"].to_decimal()*line["quantity"], status=po["status"],
                                 expected=po["expected_date"].date().isoformat(),
                                 received=received.date().isoformat() if received else None))
    return table(rows, "Outstanding deliveries · 30 Nov 2026" if incoming else
                 f"Purchase orders placed · {q.start_date} to {q.end_date} · INR")


def history(q):
    items = products(q)
    records = get_database().stock_movements.find(
        {"product_id": {"$in": list(items)}, "movement_date": q.period}
    ).sort([("movement_date", -1), ("_id", -1)]).limit(601)
    rows = [dict(product_id=x["product_id"], product=items[x["product_id"]]["name"], date=x["movement_date"].isoformat(),
                 movement=x["reference_type"], reference=x["reference_id"],
                 units=x["quantity"] * (1 if x["movement_type"] == "IN" else -1)) for x in records]
    return table(rows, f"Stock changes · {q.start_date} to {q.end_date} · UTC · signed units")
