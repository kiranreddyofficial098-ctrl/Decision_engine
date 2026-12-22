import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")


def required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Set {name} in the project .env or environment.")
    return value


MONGODB_URI = required_setting("MONGODB_URI")
MONGODB_DATABASE = required_setting("MONGODB_DATABASE")
