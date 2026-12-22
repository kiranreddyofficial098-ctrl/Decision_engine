"""Dry run by default. Use --load only for the empty local Nexora database."""
import argparse

from app.database.connection import get_database
from scripts.generate_data import generate
from scripts.validate_data import validate, verify_database


def load(db, documents):
    if db.name != "nexora" or db.client.address not in {("localhost", 27017), ("127.0.0.1", 27017)}:
        raise RuntimeError("Expected the local nexora database on port 27017")
    if not set(documents).issubset(db.list_collection_names()):
        raise RuntimeError("Run scripts.initialize_database first")
    if any(db[name].find_one({}, {"_id": 1}) for name in documents):
        raise RuntimeError("Seed stopped. Existing records found. No changes made.")
    for name, records in documents.items():
        db[name].insert_many(records)
    verify_database(db)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--load", action="store_true")
    args = parser.parse_args()
    documents = validate(generate())
    print("Validated in memory:", {k: len(v) for k, v in documents.items()})
    if args.load:
        load(get_database(), documents)
