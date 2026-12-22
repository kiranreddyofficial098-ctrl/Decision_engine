from pymongo import IndexModel

INDEXES = {
    "suppliers": [],
    "customers": [],
    "products": [IndexModel("supplier_id")],
    "inventory": [IndexModel("product_id", unique=True)],
    "orders": [
        IndexModel("customer_id"),
        IndexModel([("order_date", -1)]),
        IndexModel([("items.product_id", 1), ("order_date", -1)]),
    ],
    "purchase_orders": [IndexModel([("supplier_id", 1), ("status", 1)])],
    "stock_movements": [IndexModel([("product_id", 1), ("movement_date", -1)])],
}


def initialize_database(db):
    """Add missing collections and indexes without replacing existing data."""
    existing = set(db.list_collection_names())
    for name, indexes in INDEXES.items():
        if name not in existing:
            db.create_collection(name)
        if indexes:
            db[name].create_indexes(indexes)
