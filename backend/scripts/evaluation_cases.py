"""Fixed model fixtures and independent reference calculations for the retail snapshot."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import ceil

END = date(2026, 11, 30)
SEPTEMBER = date(2026, 9, 1)
NOVEMBER = date(2026, 11, 1)
LAST_90 = END - timedelta(days=89)


def request(text, departments, intent, metrics, start=None, **options):
    return dict(objective=text, departments=departments.split(), intent=intent, metrics=metrics.split(),
                products=[], categories=[], clarification_question=None,
                start_date=start.isoformat() if start else None, end_date=END.isoformat() if start else None,
                **options)


CASES = {
    "declining": request("Identify products whose sales declined over the last three months.",
                         "sales", "analysis", "sales_growth", SEPTEMBER, monthly=True),
    "low_stock": request("Show low stock products.", "inventory", "report", "low_stock"),
    "rising_low": request("Find products with rising sales and low stock over the last 90 days.",
                          "sales inventory", "analysis", "sales_growth low_stock", LAST_90,
                          monthly=True, population="independent"),
    "top_stock": request("Show current stock of the top five selling products.",
                         "sales inventory", "report", "current_stock units_sold", population="subset",
                         rankings=[dict(entity="product", direction="descending", metric="units_sold", limit=5)]),
    "low_sales": request("Show sales of products below their reorder levels.",
                         "sales inventory", "report", "units_sold low_stock", population="subset"),
    "reorder": request("Recommend which products to reorder based on November sales.",
                       "sales inventory", "recommendation", "units_sold current_stock reorder_quantity",
                       NOVEMBER, requires_dependency_planning=True, population="independent"),
}


def references(db):
    """Read raw records without using the production queries, analysis or recommendation helpers."""
    inventory = {row["product_id"]: row for row in db.inventory.find()}
    low = {pid for pid, row in inventory.items() if row["current_stock"] <= row["reorder_level"]}
    total, september, partial, november = (Counter() for _ in range(4))
    for order in db.orders.find({"status": "Delivered"}):
        day = order["order_date"].date()
        if not date(2025, 12, 1) <= day <= END:
            continue
        for line in order["items"]:
            pid, units = line["product_id"], line["quantity"]
            total[pid] += units
            if day >= NOVEMBER:
                november[pid] += units
            if day.year == 2026 and day.month == 9:
                september[pid] += units
                if day >= LAST_90:
                    partial[pid] += units
    best = sorted(total, key=lambda key: (-total[key], key))[:5]
    lead = {s["_id"]: s["lead_time_days"] for s in db.suppliers.find()}
    pending = defaultdict(list)
    for order in db.purchase_orders.find({"status": {"$in": ["Ordered", "In Transit"]}}):
        for item in order["items"]:
            pending[item["product_id"]].append((order["expected_date"].date(), item["quantity"]))
    reorder = {}
    for p in db.products.find():
        pid = p["_id"]
        row = inventory[pid]
        days = lead[p["supplier_id"]]
        if not november[pid] or any(day <= END for day, _ in pending[pid]):
            continue
        incoming = sum(n for day, n in pending[pid] if day <= END + timedelta(days=days))
        target = ceil(november[pid] * days / 30) + row["safety_stock"]
        gap = target - row["current_stock"] - incoming
        if gap > 0 and target <= row["max_stock_level"]:
            reorder[pid] = gap
    return {
        "declining": {k: [v, november[k]] for k, v in september.items() if november[k] < v},
        "low_stock": {k: inventory[k]["current_stock"] for k in low},
        "rising_low": {k: [partial[k], november[k]] for k in low if 0 < partial[k] < november[k]},
        "top_stock": {k: inventory[k]["current_stock"] for k in best},
        "low_sales": {k: total[k] for k in low if total[k]},
        "reorder": reorder,
    }


def answers(name, results):
    by_tool = {t["capability"]: results["task_results"][t["task_id"]] for t in results["plan"]["tasks"]}
    if name == "reorder":
        return {r["product_id"]: r["quantity"] for r in by_tool["recommend"]["recommendations"]
                if r["action"] == "reorder_product"}
    if name in {"declining", "rising_low"}:
        findings = by_tool["analyze"]["findings"]
        sales = {f["product_id"]: [f["evidence"].get("first_units"), f["evidence"].get("last_units")]
                 for f in findings if f["kind"] == "sales"}
        if name == "rising_low":
            stock = {f["product_id"] for f in findings if f["kind"] == "inventory"}
            if stock != sales.keys():
                raise ValueError("Unpaired sales and inventory findings")
        return sales
    tool, field = {"low_stock": ("get_low_stock_products", "stock"),
                   "top_stock": ("get_stock_levels", "stock"),
                   "low_sales": ("get_sales_history", "units")}[name]
    return {r["product_id"]: r[field] for r in by_tool[tool]["rows"]}
