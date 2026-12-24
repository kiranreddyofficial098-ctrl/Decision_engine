import os
from pathlib import Path

from dotenv import load_dotenv, dotenv_values

load_dotenv(Path(__file__).resolve().parents[3] / ".env")


def required_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Set {name} in the project .env or environment.")
    return value


ADMIN_KEY = os.getenv("NEXORA_ADMIN_KEY") or dotenv_values(
    Path(__file__).resolve().parents[3] / ".env.admin").get("NEXORA_ADMIN_KEY", "")

MONGODB_URI = required_setting("MONGODB_URI")
MONGODB_DATABASE = required_setting("MONGODB_DATABASE")
OLLAMA_MODEL = "qwen3:4b"
OLLAMA_SELECTIVE_THINKING = os.getenv("OLLAMA_SELECTIVE_THINKING", "0").strip() == "1"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
