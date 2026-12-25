from app.database.connection import get_database
from app.schemas.research import FilterError, table
from app.tools.product_tools import find_ids, products


from app.schemas.ranking import RankingContract

METRICS = {"units_sold": "units", "revenue": "revenue", "profit": "profit"}
GROUPS = {"product": ("region", "category"), "category": ("region",)}
RANKINGS = {entity: RankingContract(entity=entity, filter_field=field, groups=GROUPS.get(entity, ()), nested_groups=entity == "product", metrics=({**METRICS, "selling_price": "price"} if entity == "product" else METRICS), default_metric='units_sold', identity=key, maximum=limit)
            for entity, key, field, limit in (("product", "product_id", "products", 500),
                                              ("category", "category", "categories", 6),
                                              ("region", "region", "region", 500))}


def rank_sales(rows, catalogue, people, rank, *, include_ties=False):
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
    winners = contract.sort(rows, rank)
    if include_ties and winners and rank.limit == 1:
        column = contract.metrics[rank.metric]
        return sorted((r for r in rows if r[column] == winners[0][column]),
                      key=lambda r: r[contract.identity])
    return winners


def grouped_sales(rows, catalogue, buyers, rank):
    """Limit each partition separately, including eligible unsold items for bottom ranks."""
    dimension = rank.per
    records = buyers if dimension == "region" else catalogue
    members = {}
    for key, doc in records.items():
        members.setdefault(doc[dimension], {})[key] = doc
    partitions = {name: [] for name in members}
    for row in rows:
        partitions[row[dimension]].append(row)
    result = []
    for name in sorted(partitions):
        products_in_scope = catalogue if dimension == "region" else members[name]
        customers_in_scope = members[name] if dimension == "region" else buyers
        ranked = rank_sales(partitions[name], products_in_scope, customers_in_scope, rank)
        result.extend({**row, dimension: name} for row in ranked)
    return result


def rank_paths(rows, catalogue, buyers, rank, paths):
    """Rank only observed parent tuples, never a cross product of dimension values."""
    fields = tuple(paths[0])
    if fields[-1] != rank.per or any(tuple(path) != fields for path in paths):
        raise FilterError("Inconsistent ranking paths.")
    buckets = {tuple(path.values()): [] for path in paths}
    for row in rows:
        key = tuple(row[field] for field in fields)
        if key in buckets:
            buckets[key].append(row)
    result = []
    for key, members in buckets.items():
        scope = dict(zip(fields, key))
        items = {pid: item for pid, item in catalogue.items()
                 if all(item[k] == value for k, value in scope.items() if k in item)}
        eligible = {cid: customer for cid, customer in buyers.items()
                    if all(customer[k] == value for k, value in scope.items() if k in customer)}
        winners = rank_sales(members, items, eligible, rank, include_ties=True)
        result.extend({**row, **scope} for row in winners)
    return result


def sales(q, group):
    if group == "top" and not q.ranking:
        raise FilterError("Specify a product ranking before selecting products.")
    db = get_database()
    catalogue = products(q)
    if q.ranking and q.ranking.metric == "selling_price":
        if q.ranking.per or q.region or q.customer:
            raise FilterError("Catalogue prices are company-wide. Remove the regional or customer scope.")
        prices = [dict(product_id=pid, product=p["name"], category=p["category"], price=p["selling_price"].to_decimal())
                  for pid, p in catalogue.items()]
        return table(RANKINGS["product"].sort(prices, q.ranking), "Catalogue prices in INR", q.ranking)
    customers = list(db.customers.find({}, {"name": 1, "region": 1, "state": 1}))
    people = {c["_id"]: c for c in customers}
    customer_ids = set(people)
    if q.customer:
        customer_ids &= find_ids(customers, [q.customer], ("name", "_id"), "customer")
    if q.region:
        region_ids = {c["_id"] for c in customers if q.region.casefold() in (c["region"].casefold(), c.get("state", "").casefold())}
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
    fields = tuple(q.group_paths[0]) if q.group_paths else ((q.ranking.per,) if q.ranking and q.ranking.per else ())
    if "region" in fields or q.by_region:
        pipeline.extend([
            {"$lookup": {"from": "customers", "localField": "customer_id",
                         "foreignField": "_id", "as": "buyer"}},
            {"$unwind": "$buyer"},
        ])
        dimensions["region"] = "$buyer.region"
    if group == "top":
        dimensions.update(product_id="$items.product_id")
    if group == "product":
        dimensions.update(product_id="$items.product_id", product="$items.product_name")
    if group == "brand":
        pipeline.extend([{"$lookup": {"from": "products", "localField": "items.product_id",
                                     "foreignField": "_id", "as": "catalogue"}},
                         {"$unwind": "$catalogue"}])
        dimensions["brand"] = "$catalogue.brand"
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
        rank = q.ranking
        buyers = {k: people[k] for k in customer_ids}
        if q.group_paths:
            rows = rank_paths(rows, catalogue, buyers, rank, q.group_paths)
        elif rank.per:
            rows = grouped_sales(rows, catalogue, buyers, rank)
        else:
            rows = rank_sales(rows, catalogue, buyers, rank)
        label = f"{'Bottom' if rank.ascending else 'Top'} {rank.limit} by {rank.metric} · "
        if rank.per:
            label += f"Per {rank.per} · "
    return table(rows, label + f"Delivered sales · {q.start_date} to {q.end_date} · INR · gross profit", q.ranking, fields)
