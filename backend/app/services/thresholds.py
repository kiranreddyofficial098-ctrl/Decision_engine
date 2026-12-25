"""Ground explicit metric-first thresholds in user text before plan validation."""
from decimal import Decimal
import re

from app.services.diagnostics import InvalidChoice


OPERATORS = {
    "lte": ("at most", "no more than", "not above", "<=", "≤"),
    "gte": ("at least", "no less than", "not below", ">=", "≥"),
    "lt": ("below", "under", "less than", "fewer than", "<"),
    "gt": ("above", "over", "more than", "greater than", ">"),
    "eq": ("exactly", "equal to", "==", "="),
}
WORDS = {word: op for op, words in OPERATORS.items() for word in words}
SCALE = {"k": 1000, "thousand": 1000, "lakh": 100000, "crore": 10000000,
         "million": 1000000, "dozen": 12}
BOUND = re.compile(
    r"\s*(?:is |of )?(?P<op>" + "|".join(map(re.escape, WORDS)) + r")\s*"
    r"(?P<currency>₹|rs\.?|inr)?\s*"
    r"(?P<number>[+-]?(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)(?:\.\d+)?)"
    r"(?:\s*(?P<scale>k|thousand|lakhs?|crores?|million|dozen)\b)?"
    r"(?:\s*(?P<unit>%|percent(?:age points?)?\b|inr\b|rupees?\b|units?\b|pieces?\b))?"
    r"(?![\w%]|[.,]\d|\s*(?:days?|months?|years?|hours?)\b)"
)


def ground_thresholds(message, data, measures):
    if (not isinstance(data, dict) or data.get("intent") not in ("analysis", "report", "recommendation")
            or data.get("clarification_question")):
        return
    text = " ".join(message.lower().split())
    names = {}
    for key, measure in measures.items():
        for label in (key.replace("_", " "), *measure.aliases):
            names.setdefault(label, set()).add(key)
    if not names:
        return
    pattern = r"\b(?:" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")\b"
    conditions = data.get("conditions") or []
    if not isinstance(conditions, list) or not all(isinstance(c, dict) for c in conditions):
        return
    used = set()
    for match in re.finditer(pattern, text):
        bound = BOUND.match(text, match.end())
        if not bound or len(names[match[0]]) != 1:
            continue
        key, = names[match[0]]
        unit = measures[key].unit
        suffix = bound["unit"] or ""
        scale = (bound["scale"] or "").rstrip("s")
        units = set()
        if bound["currency"] or suffix.startswith(("inr", "rupee")) or scale in ("lakh", "crore"):
            units.add("INR")
        if suffix.startswith(("%", "percent")):
            units.add("percent")
        if suffix.startswith(("unit", "piece")) or scale == "dozen":
            units.add("units")
        if units and units != {unit}:
            data["clarification_question"] = f"What threshold in {unit} should I use for {match[0]}?"
            return
        value = Decimal(bound["number"].replace(",", "")) * SCALE.get(scale, 1)
        op = WORDS[bound["op"]]
        candidates = [c for c in conditions if c.get("metric") == key and c.get("value") is not None]
        if len(candidates) > 1:
            candidates = [c for c in candidates if c.get("operator") == op and c.get("value") == float(value)]
        if len(candidates) != 1 or id(candidates[0]) in used:
            message = f"Include a numeric condition for {key} {op} {value} ({unit})."
            existing = [i for i,c in enumerate(conditions) if c.get("metric")==key]
            if not existing:
                raise InvalidChoice(message, missing_item=("conditions","metric",key))
            raise InvalidChoice(message, repair_paths=tuple(
                ("conditions",i,field) for i in existing for field in ("value","reference_metric")))
        used.add(id(candidates[0]))
        candidates[0].update(operator=op, value=float(value))
