"""Run from backend with python -m scripts.initialize_database."""

from app.database.connection import get_database
from app.database.indexes import INDEXES, initialize_database


if __name__ == "__main__":
    db = get_database()
    initialize_database(db)
    for name in INDEXES:
        print(f"{db.name}.{name}: {', '.join(db[name].index_information())}")
