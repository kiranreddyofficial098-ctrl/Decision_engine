from app.database.connection import get_database
from app.schemas.research import FilterError, table
from app.tools.product_tools import find_ids, products


from app.schemas.ranking import RankingContract

METRICS = {"units_sold": "units", "revenue": "revenue", "profit": "profit"}
RANKINGS = {entity: RankingContract(entity=entity, metrics=METRICS, identity=key, maximum=limit)
            for entity, key, limit in (("product", "product_id", 500), ("category", "category", 6),
                                       ("region", "region", 500))}


def rank_sales(rows, catalogue, people, rank):
    contract = RANKINGS[rank.entity]
    if rank.ascending:
        sold = {r[contract.identity] for r in rows}
        if rank.entity == "product":
            missing = [dict(product_id=pid, product=p["name"], category=p["category"])
                       for pid, p in catalogue.items() if pid not in sold]
        else:
            records = catalogue if rank.entity == "category" else people
            missing = [{contract.identity: name} for name in {p[contract.identity] for p in records.values()} - sold]
        rows = rows + [dict(**item, units=0, revenue=0, cost=0, profit=0) for item in missing]
    return contract.sort(rows, rank)


def sales(q, group):
    if group == "top" and not q.ranking:
        raise FilterError("Specify a product ranking before selecting products.")
    db = get_database()
    catalogue = products(q)
    customers = list(db.customers.find({}, {"name": 1, "region": 1}))
    people = {c["_id"]: c for c in customers}
    customer_ids = set(people)
    if q.customer:
        customer_ids &= find_ids(customers, [q.customer], ("name", "_id"), "customer")
    if q.region:
        region_ids = {c["_id"] for c in customers if c["region"].casefold() == q.region.casefold()}
        if not region_ids:
            raise FilterError("Unknown customer region.")
        customer_ids &= region_ids

    if q.regions:
        customer_ids &= {cid for cid, person in people.items() if person["region"] in q.regions}
    dimensions = {}
    pipeline = [
        {"$match": {"status": "Delivered", "order_date": q.period,
                    "customer_id": {"$in": list(customer_ids)}}},
        {"$unwind": "$items"},
        {"$match": {"items.product_id": {"$in": list(catalogue)}}},
    ]
    if group == "top":
        dimensions.update(product_id="$items.product_id")
    if group == "product":
        dimensions.update(product_id="$items.product_id", product="$items.product_name")
    if group == "customer":
        dimensions.update(order_id="$_id", customer="$customer_id",
                          date={"$dateToString": {"date": "$order_date", "format": "%Y-%m-%d"}})
    if group in ("category", "region"):
        collection, field = ("products", "items.product_id") if group == "category" else ("customers", "customer_id")
        pipeline.extend([{"$lookup": {"from": collection, "localField": field,
                                      "foreignField": "_id", "as": "related"}},
                         {"$unwind": "$related"}])
        dimensions[group] = "$related." + group
    if q.monthly and group not in ("customer", "top") and not q.ranking:
        dimensions["month"] = {"$dateToString": {"date": "$order_date", "format": "%Y-%m"}}

    pipeline.extend([
        {"$group": {"_id": dimensions or None, "units": {"$sum": "$items.quantity"},
                    "revenue": {"$sum": {"$multiply": ["$items.unit_price", "$items.quantity"]}},
                    "cost": {"$sum": {"$multiply": ["$items.unit_cost", "$items.quantity"]}}}},
    ])
    if group != "top" and not q.ranking:
        pipeline.extend([{"$sort": {"_id.month": 1, "_id.date": -1, "revenue": -1, "_id": 1}},
                         {"$limit": 601}])
    rows = []
    for doc in db.orders.aggregate(pipeline, maxTimeMS=4000):
        row = doc["_id"] or {}
        if group == "top":
            row["product"] = catalogue[row["product_id"]]["name"]
            row["category"] = catalogue[row["product_id"]]["category"]
        if "customer" in row:
            cid = row["customer"]
            row["customer"] = f'{cid} · {people[cid]["name"]}'
        revenue, cost = doc["revenue"].to_decimal(), doc["cost"].to_decimal()
        rows.append(dict(**row, units=doc["units"], revenue=revenue, cost=cost, profit=revenue-cost))
    label = ""
    if q.ranking:
        rows = rank_sales(rows, catalogue, {k: people[k] for k in customer_ids}, q.ranking)
        rank = q.ranking
        label = f"{'Bottom' if rank.ascending else 'Top'} {rank.limit} by {rank.metric} · "
    return table(rows, label + f"Delivered sales · {q.start_date} to {q.end_date} · INR · gross profit", q.ranking)
