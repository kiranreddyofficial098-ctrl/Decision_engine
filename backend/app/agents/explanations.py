"""Explain calculated evidence and check optional model commentary per finding."""
import json
import re
from decimal import Decimal

from pydantic import ValidationError

from app.schemas.insights import Interpretation
from app.services.diagnostics import InvalidChoice


def units(count):
    return f"{count} unit" if count == 1 else f"{count} units"


def explain(values):
    """Read results from the calculation tools. Never infer missing measures as zero."""
    e = values
    parts = []
    if {"stock", "lead_days", "lead_demand", "safety_stock", "incoming_in_time", "shortfall"} <= e.keys():
        target = e["lead_demand"] + e["safety_stock"]
        available = e["stock"] + e["incoming_in_time"]
        days = e["lead_days"]
        parts.append(f"Expected demand during the {days}-day lead time is {units(e['lead_demand'])}. "
                     f"With {units(e['safety_stock'])} of safety stock, the target is {target}. "
                     f"Available supply is {available} ({e['stock']} on hand plus {e['incoming_in_time']} due in time).")
        if e["shortfall"]:
            parts.append(f"The shortfall is {units(e['shortfall'])}.")
        if e.get("stockout_risk") == "yes":
            parts.append("Stock may run out before delivery.")
        elif e.get("stockout_risk") == "no" and not e["shortfall"]:
            parts.append("Confirmed arrivals cover the gap." if e["stock"] < target
                         else "On-hand stock already covers the target.")
    if e.get("excess_units", 0) > 0:
        parts.append(f"Stock exceeds the maximum by {units(e['excess_units'])}.")
    elif "stock" in e and "reorder_level" in e:
        delta = e["stock"] - e["reorder_level"]
        position = f"{units(abs(delta))} {'above' if delta > 0 else 'below'}" if delta else "at"
        parts.append(f"Stock is {position} the reorder level of {e['reorder_level']}.")
    if "coverage_days" in e:
        parts.append(f"Current stock covers about {e['coverage_days']} days at the observed sales rate.")
    if {"first_month", "first_units", "last_month", "last_units", "units_change_pct"} <= e.keys():
        parts.append(f"Unit sales changed from {e['first_units']} in {e['first_month']} to "
                     f"{e['last_units']} in {e['last_month']} ({e['units_change_pct']:+g}%).")
    if "gross_margin_pct" in e:
        parts.append(f"Gross profit as a share of revenue was {e['gross_margin_pct']}%.")
    if "projected_units" in e and "forecast_days" in e:
        parts.append(f"At the observed rate, projected demand is {e['projected_units']} units "
                     f"over {e['forecast_days']} days.")
    if not parts and {"units", "revenue_inr"} <= e.keys():
        from app.agents.response import inr
        parts.append(f"{units(e['units'])} sold for {inr(e['revenue_inr'])} in revenue.")
    return " ".join(parts) or None


RULE = """You are a business analyst. Select up to five distinct finding IDs.
For each, give one brief strategic implication under 30 words. Explain what to monitor or
why it matters. Do not repeat the calculation, invent causes, give orders or change policy.
The reorder threshold alone does not imply a shortage. Trust the calculated lead-time risk.
Use words only. If citing a quantity use [field_name] from that finding, never bare digits.
Example style: Delivery delays could erode the available buffer."""

REFERENCE = re.compile(r"\[([a-z][a-z0-9_]*)(?:=(-?\d+(?:\.\d+)?))?\]")
NUMBER = r"(?<![\w.,+\-])(-?\d+(?:\.\d+)?)"
QUANTITIES = {
    "below_reorder_by": r"units? below (?:the )?reorder level",
    "stock": r"units? on hand",
    "safety_stock": r"units? of safety stock",
    "excess_units": r"units? above (?:the )?maximum",
    "lead_days": r"days? (?:of )?lead time",
    "coverage_days": r"days? (?:of )?(?:stock )?cover(?:age)?",
    "units": r"units? sold",
    "gross_margin_pct": r"% gross margin",
    "units_change_pct": r"% (?:sales |unit )?(?:change|growth)",
}


def briefing(finding):
    """Give the model derived relationships, with exact measures available by reference."""
    e = finding.evidence
    facts = {}
    if "stock" in e:
        for key in ("maximum", "reorder_level", "safety_stock"):
            if key in e:
                facts["stock_vs_" + key] = ("below" if e["stock"] < e[key] else
                                           "above" if e["stock"] > e[key] else "equal")
        if "shortfall" in e:
            facts["lead_time_target"] = "shortfall" if e["shortfall"] else "covered"
            if "incoming_in_time" in e:
                facts["timely_arrivals"] = bool(e["incoming_in_time"])
        if "stockout_risk" in e:
            facts["stockout_risk"] = e["stockout_risk"]
        if "coverage_days" in e and "lead_days" in e:
            facts["stock_lasts_through_lead_time"] = e["coverage_days"] >= e["lead_days"]
    if "units_change_pct" in e:
        n = e["units_change_pct"]
        facts["sales_trend"] = "rising" if n > 0 else "falling" if n < 0 else "flat"
    if "gross_margin_pct" in e:
        n = e["gross_margin_pct"]
        facts["margin"] = "positive" if n > 0 else "negative" if n < 0 else "break-even"
    return {"kind": finding.kind, "facts": facts or e, "available_fields": list(e)}


def grounded_text(text, values):
    """Bind every numerical citation to the named measure in this finding."""
    if len(text) > 300 or re.search(r"\]\s*(?:days?|units?|percent|rupees?)\b", text, re.I):
        return None
    unchecked = REFERENCE.sub(" ", text)
    for key, unit in QUANTITIES.items():
        if type(values.get(key)) in (float, int):
            unchecked = re.sub(NUMBER + r"\s*" + unit + r"\b",
                lambda m: " " if Decimal(m[1]) == Decimal(str(values[key])) else m[0], unchecked, flags=re.I)
    if re.search(r"[\d₹%$€£\[\]]", unchecked):
        return None
    if re.search(r"\b(?:order|buy|sell|approve|execute|cancel|place|transfer)\b", text, re.I):
        return None
    if values.get("shortfall", 0) > 0 and re.search(
            r"\b(?:no (?:shortfall|reorder|replenishment)|fully covered|target is covered)\b", text, re.I):
        return None
    if "units_change_pct" in values:
        change = values["units_change_pct"]
        if ((change <= 0 and re.search(r"\b(?:rising sales|sales (?:rose|grew|increased))\b",text,re.I))
                or (change >= 0 and re.search(r"\b(?:declining sales|sales (?:fell|declined|decreased))\b",text,re.I))):
            return None
    if "stock" in values:
        positive = re.sub(r"\b(?:no|without|zero) (?:immediate |projected |expected )?"
                          r"(?:risk of (?:a )?)?(?:stockouts?|shortages?|shortfall|running out)\b", "", text, flags=re.I)
        if values.get("stockout_risk") == "no" and re.search(
                r"\b(?:imminent|urgent|shortages?|stockouts?|run out|shortfall)\b", positive, re.I):
            return None
        if ("maximum" not in values or values["stock"] <= values["maximum"]) and re.search(
                r"\b(?:overstock\w*|excess (?:stock|inventory)|surplus)\b", text, re.I):
            return None
        if values.get("stockout_risk") == "yes" and re.search(
                r"\b(?:sufficient|adequate|no (?:immediate )?(?:risk|shortage|stockouts?)|fully covered)\b", text, re.I):
            return None

    def render(match):
        field, stated = match.groups()
        value = values.get(field)
        if type(value) not in (float, int) or (stated is not None and Decimal(stated) != Decimal(str(value))):
            raise ValueError("Invalid evidence reference")
        label = field.removesuffix("_pct").removesuffix("_inr").replace("_", " ")
        amount = f"₹{value}" if field.endswith("_inr") else f"{value}%" if field.endswith("_pct") else str(value)
        return f"{label} {amount}"

    try:
        rendered = REFERENCE.sub(render, text)
    except ValueError:
        return None
    return rendered if len(rendered) <= 300 else None


def parse_insights(content, evidence):
    """Keep valid siblings even if another entry is malformed or unsupported."""
    try:
        body = json.loads(content)
    except (TypeError, ValueError):
        raise InvalidChoice("Return a JSON object with an insights array.") from None
    items = body.get("insights") if isinstance(body, dict) else None
    if not isinstance(items, list) or not items:
        raise InvalidChoice("Use one to five distinct supplied finding IDs.")
    accepted = {}
    for raw in items:
        try:
            item = Interpretation.model_validate(raw)
        except ValidationError:
            continue
        fid = item.finding_id
        if fid not in evidence or fid in accepted:
            continue
        sentence = grounded_text(item.explanation, evidence[fid])
        if sentence:
            accepted[fid] = item.model_copy(update={"explanation": sentence})
        if len(accepted) == 5:
            break
    if not accepted:
        raise InvalidChoice("Use short qualitative observations for supplied IDs. Omit numbers and commands. "
                            "Respect stock risk and maximum levels.")
    return list(accepted.values()), len(items) - len(accepted)
