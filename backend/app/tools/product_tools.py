from app.database.connection import get_database
from app.schemas.research import FilterError, table


def key(value):
    return "".join(c for c in value.casefold() if c.isalnum())


def find_ids(records, terms, fields, label):
    selected = set()
    for term in terms:
        token = key(term)
        if not token:
            raise FilterError(f"Invalid {label} filter.")
        matches = [r for r in records if token in [key(r[f]) for f in fields]]
        if not matches:
            matches = [r for r in records if token in key(r["name"])]
            if len(matches) > 1:
                raise FilterError(f"Ambiguous {label}. Specify a full name or ID.")
        if not matches:
            raise FilterError(f"No matching {label}. Check the name or ID.")
        if label == "customer" and len(matches) > 1:
            raise FilterError("Multiple customers share that name. Specify a customer ID.")
        selected.update(r["_id"] for r in matches)
    return selected


def products(q):
    db = get_database()
    records = list(db.products.find({}, limit=501))
    if len(records) > 500:
        raise FilterError("Catalogue exceeds the local demonstration limit.")
    ids = find_ids(records, q.products, ("_id", "name", "brand"), "product") if q.products else {
        r["_id"] for r in records}
    for_filter = {key(category).removesuffix("s") for category in q.categories}
    if for_filter:
        def category(r):
            return key(r["category"]).removesuffix("s")
        if not for_filter <= {category(r) for r in records}:
            raise FilterError("Unknown category. Use a catalogue category such as Smartphones.")
        ids &= {r["_id"] for r in records if category(r) in for_filter}
    if q.supplier:
        suppliers = find_ids(list(db.suppliers.find()), [q.supplier], ("_id", "name"), "supplier")
        ids &= {r["_id"] for r in records if r["supplier_id"] in suppliers}
    if not ids:
        raise FilterError("No products match the combined filters.")
    return {r["_id"]: r for r in records if r["_id"] in ids}


def details(q):
    return table([dict(product_id=pid, product=p["name"], brand=p["brand"], category=p["category"],
                       price=p["selling_price"].to_decimal(), cost=p["cost_price"].to_decimal(),
                       supplier=p["supplier_id"]) for pid, p in products(q).items()], "Catalogue · INR")
