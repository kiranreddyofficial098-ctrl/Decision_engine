"""Run from backend with python -m scripts.test_connection."""

from pymongo.errors import PyMongoError

from app.database.connection import get_database


def main() -> int:
    try:
        database = get_database()
        database.command("ping")
    except (PyMongoError, ValueError) as error:
        print(f"MongoDB connection failed ({type(error).__name__}). "
              "Check the MongoDB service and .env settings.")
        return 1

    print("MongoDB connection successful.")
    print(f"Selected database: {database.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
