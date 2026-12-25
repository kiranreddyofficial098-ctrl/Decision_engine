"""Summarize retained Groq diagnostics without displaying request or response content."""
import json
from collections import Counter
from pathlib import Path


def summarize(lines):
    counts = Counter()
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            counts["invalid"] += 1
            continue
        if not isinstance(row, dict) or row.get("provider") != "groq":
            continue
        if not row.get("provider_called"):
            counts["local_reuse"] += int(row.get("cache_hit") is True)
            continue
        usage = row.get("tokens") or {}
        charged = usage.get("rate_limit_tokens")
        cached = usage.get("cached_input")
        if type(charged) is not int or type(cached) is not int:
            counts["unknown"] += 1
            continue
        counts["measured"] += 1
        counts["hits"] += int(cached > 0)
        counts["cached"] += cached
        counts["charged"] += charged
    return counts


if __name__ == "__main__":
    log = Path(__file__).resolve().parents[1] / "logs" / "groq.jsonl"
    if not log.exists():
        raise SystemExit("No Groq diagnostics yet.")
    with log.open(encoding="utf-8") as stream:
        stats = summarize(stream)
    print("Current Groq log, including retries")
    print(f"Prompt cache hits: {stats['hits']} of {stats['measured']} measured calls")
    print(f"Cached input tokens: {stats['cached']:,}")
    print(f"Rate-limit tokens for measured calls: {stats['charged']:,}")
    print(f"Calls with unknown usage excluded: {stats['unknown']}")
    print(f"Local interpretation reuses: {stats['local_reuse']}")
    if stats["invalid"]:
        print(f"Unreadable records skipped: {stats['invalid']}")
