"""Compose answers from validated evidence without sending rows to a provider."""
from app.agents.base import Contract
from app.schemas.insights import Analysis, Decision


class Answer(Contract):
    message: str
    received_from: list[str]


def inr(value):
    whole, fraction = f"{abs(value):.2f}".split(".")
    groups = [whole[-3:]]
    rest = whole[:-3]
    while rest:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    return ("-" if value < 0 else "") + "₹" + ",".join(groups) + (("." + fraction) if fraction != "00" else "")


def describe(values):
    pieces = []
    for key, value in values.items():
        if key in {"product", "product_id"}:
            continue
        if key.endswith("_inr") or key in {"revenue", "cost", "profit", "price"}:
            value = inr(value)
        if key.endswith("_pct"):
            value = f"{value}%"
        pieces.append(f"{key.removesuffix('_inr').removesuffix('_pct').replace('_', ' ')} {value}")
    return ", ".join(pieces)


def summarize(analysis):
    lines = []
    for f in analysis.findings:
        if f.report:
            tab = f.report
            if tab.capability == "get_stock_levels" and tab.rows and not tab.truncated:
                low = sum(r.stock <= r.reorder for r in tab.rows if r.stock is not None and r.reorder is not None)
                excess = sum(r.stock > r.maximum for r in tab.rows if r.stock is not None and r.maximum is not None)
                lines.append(f"Across {len(tab.rows)} products, {low} are at or below reorder level and {excess} exceed maximum stock.")
            for row in tab.rows[:3]:
                fact = describe(row.model_dump(exclude_none=True))
                subject = row.product or f.subject
                if tab.ranking:
                    subject = row.product or row.category or row.region or f.subject
                    label = "lowest" if tab.ranking.ascending else "highest"
                    metric = tab.ranking.metric.replace("_", " ")
                    scope = ", ".join(filter(None, [tab.region, *tab.categories]))
                    if len(tab.rows) == 1:
                        if tab.ranking.metric == "profit":
                            lines.append(f"{subject} ranked {label} by gross profit at {inr(row.profit)}.")
                            continue
                        area = f" in {scope}" if scope else ""
                        lines.append(f"{subject} ranked {label}{area} by {metric}, with {row.units} units sold "
                                     f"and {inr(row.revenue)} in revenue.")
                        continue
                    subject += f" ({label} first by {metric}" + (f", {scope}" if scope else "") + ")"
                lines.append(f"{subject} — {fact}.")
            if len(tab.rows) > 3:
                lines.append(f"Showing three of {len(tab.rows)} returned records. See the table below.")
        else:
            e = f.evidence
            if f.kind == "comparison":
                lines.append(f"{f.subject} — {describe(e)}.")
            elif "ranking" in e:
                if e["rank_by"] == "profit":
                    lines.append(f"{f.subject} ranked {e['rank']} by gross profit ({e['ranking']}) at {inr(e['gross_profit_inr'])}.")
                    continue
                direction = "lowest" if e["ranking"] == "lowest first" else "highest"
                lines.append(f"{f.subject} ranked {e['rank']} ({direction} first) by {e['rank_by']}, "
                             f"with {e['units']} units sold and {inr(e['revenue_inr'])} in revenue.")
            elif "above_reorder_level" in e:
                verdict = "above" if e["above_reorder_level"] == "yes" else "at or below"
                lines.insert(0, f"{f.subject} has {e['stock']} units on hand, {verdict} the reorder level of "
                             f"{e['reorder_level']} units. " + ("Stock is sufficient by that threshold."
                             if verdict == "above" else "It is time to review replenishment."))
            elif "excess_stock" in e:
                verdict = "has excess stock" if e["excess_stock"] == "yes" else "has no excess stock"
                lines.insert(0, f"{f.subject} {verdict}. There are {e['stock']} units on hand against a maximum of {e['maximum']}.")
            else:
                lines.append(f"{f.subject} — {describe(e)}.")
    if len(lines) > 5:
        lines = lines[:5] + ["See the remaining findings below."]
    if analysis.interpretations:
        lines.append("AI interpretation — " + analysis.interpretations[0].explanation)
    if analysis.limitations:
        lines.append(analysis.limitations[0])
    if not lines:
        lines.append("No matching records were found.")
    if any(f.kind in {"sales", "comparison"} or (f.report and "Delivered sales" in f.report.scope) for f in analysis.findings):
        lines.append(f"Sales period {analysis.period}.")
    return " ".join(lines)


def supporting_summary(decision):
    findings = decision.supporting_results
    inventory = {f.product_id: f.evidence for f in findings if f.kind == "inventory"}
    groups = {}
    for f in findings:
        if "ranking" in f.evidence:
            groups.setdefault(f.evidence.get("rank_entity", "product"), []).append(f)
    lines = []
    for entity, ranked in groups.items():
        metric = ranked[0].evidence["rank_by"]
        products = []
        for f in ranked[:10]:
            inv = inventory.get(f.product_id, {})
            verdict = ""
            if "shortfall" in inv and not inv["shortfall"] and inv["stockout_risk"] == "no":
                verdict = ", no reorder needed"
            value = (inr(f.evidence["gross_profit_inr"]) if metric == "profit" else
                     inr(f.evidence["revenue_inr"]) if metric == "revenue" else f"{f.evidence['units']} sold")
            products.append(f"{f.subject} ({value}{verdict})")
        order = ranked[0].evidence["ranking"]
        title = "Categories" if entity == "category" else entity.capitalize() + "s"
        lines.append(f"{title} by {metric.replace('_', ' ')} ({order}) — " + ", ".join(products) + ".")
        if entity == "product" and len(ranked) == 1:
            inv = inventory.get(ranked[0].product_id, {})
            if "shortfall" in inv:
                lines.append(f"Stock is {inv['stock']} units. Expected demand over {inv['lead_days']} days is "
                             f"{inv['lead_demand']} units plus {inv['safety_stock']} units of safety stock. "
                             f"{inv['incoming_in_time']} units are due within that period.")
    measures = [f for f in findings if f.kind == "sales" and not f.product_id
                and "ranking" not in f.evidence and f.capability != "get_category_sales"]
    lines.extend(f"Category — {f.subject}." for f in findings
                 if f.capability == "get_category_sales" and "ranking" not in f.evidence)
    lines.extend(f"{f.subject} — {describe(f.evidence)}." for f in measures[:5])
    if lines and decision.period:
        lines.append(f"Sales period {decision.period}.")
    return lines


def respond(payload):
    data, = payload.upstream.values()
    if "recommendations" in data:
        decision = Decision.model_validate(data)
        lines = supporting_summary(decision)
        for item in decision.recommendations[:3]:
            action = f"reorder {item.quantity} units" if item.quantity else {
                "review_clearance": "consider a clearance sale", "review_demand": "review demand",
                "check_supply": "check incoming supply", "review_margin": "review the gross margin"
            }[item.action]
            lines.append(f"For {item.product}, I suggest you {action}. {item.reason}")
        if len(decision.recommendations) > 3:
            lines.append("More recommendations are listed below.")
        message = " ".join(lines + decision.limitations) or "No supported recommendation was found."
    else:
        message = summarize(Analysis.model_validate(data))
    return Answer(message=message, received_from=list(payload.upstream))
