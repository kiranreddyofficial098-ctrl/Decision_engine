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


def grouped_summary(findings):
    """Join ranked rows by their complete lineage, and shared inventory by product ID."""
    reports = [f.report for f in findings if f.report and f.report.ranking and f.report.ranking.per]
    inventory = {f.product_id: f.evidence for f in findings if f.kind == "inventory"}
    suppliers = {row.product_id: row.supplier for f in findings if f.report
                 and f.report.capability == "get_supplier_details" for row in f.report.rows if row.supplier}
    nested = any(len(tab.group_fields) > 1 for tab in reports)
    if not reports or not (nested or inventory or suppliers):
        return []
    lines = []
    if inventory:
        lines.append("Company-wide stock is sufficient when it exceeds the reorder level.")
    children = {tab.ranking.within for tab in reports if tab.ranking.within}
    parent_rows = {}
    def value(row, rank):
        return f"{row.units} sold" if rank.metric == "units_sold" else f"{rank.metric} {inr(getattr(row, rank.metric))}"

    for finding in findings:
        tab = finding.report
        if not tab or not tab.ranking or tab.ranking.entity not in children:
            continue
        for row in tab.rows:
            path = tuple(getattr(row, k) for k in tab.group_fields) + (getattr(row, tab.ranking.entity),)
            parent_rows.setdefault(tab.ranking.entity, {})[path] = value(row, tab.ranking)
    for tab in reports:
        spec = tab.ranking
        if spec.entity in children:
            continue
        groups = {}
        parents = parent_rows.get(spec.within, {})
        groups.update({key: [] for key in parents})
        for row in tab.rows:
            path = tuple(getattr(row, k) for k in tab.group_fields or (spec.per,))
            item = f"{getattr(row, spec.entity)} ({value(row, spec)})"
            if row.product_id and suppliers:
                item += f" from {suppliers.get(row.product_id, 'unknown supplier')}"
            if row.product_id and inventory:
                evidence = inventory.get(row.product_id)
                if evidence:
                    stock, threshold = evidence["stock"], evidence["reorder_level"]
                    verdict = "sufficient" if stock > threshold else "low"
                    item += f", stock {stock} vs reorder level {threshold} ({verdict})"
                else:
                    item += ", stock unknown"
            groups.setdefault(path, []).append(item)
        for path, items in groups.items():
            label = " / ".join(path)
            if path in parents:
                label += f" ({parents[path]})"
            lines.append(f"{label} \u2014 {', '.join(items) or 'No matching results'}.")
    return lines


def operation_lines(findings):
    lines = []
    for f in findings:
        tab = f.report
        if not tab or not tab.operation_step:
            continue
        entries = []
        for row in tab.rows[:12]:
            fields = list(tab.group_fields)
            if tab.ranking:
                fields += [tab.ranking.entity, {"units_sold":"units","selling_price":"price",
                            "lead_time_days":"lead_days"}.get(tab.ranking.metric,tab.ranking.metric)]
            else:
                fields += ["product","units","revenue","profit"]
            fact = {k:getattr(row,k) for k in fields if getattr(row,k) is not None}
            entries.append(" · ".join(str(v) if k in ("product","category","region","brand","supplier","product_id")
                                      else describe({k:v}) for k,v in fact.items()))
        if len(tab.rows)>12:
            entries.append(f"{len(tab.rows)-12} more in the results table")
        lines.append(f"{tab.scope} — " + ("; ".join(entries) or "No matching records") + ".")
    return lines


def summarize(analysis):
    operations = operation_lines(analysis.findings)
    if operations:
        return " ".join(operations + [f"Sales period {analysis.period}."])
    grouped_lines = grouped_summary(analysis.findings)
    if grouped_lines:
        return " ".join([*grouped_lines, *analysis.limitations, f"Sales period {analysis.period}."])

    lines = []
    grouped = {}
    suppliers = {row.product_id: row.supplier for f in analysis.findings if f.report
                 and f.report.capability == "get_supplier_details" for row in f.report.rows}
    selected = {f.report.ranking.within for f in analysis.findings
                if f.report and f.report.ranking and f.report.ranking.per and f.report.ranking.within}

    def measure(row, spec):
        return f"{row.units} units" if spec.metric == "units_sold" else inr(getattr(row, spec.metric))

    parents = {}
    inventory = {f.product_id: f for f in analysis.findings if f.kind == "inventory"
                 and f.product_id and "safety_stock" in f.evidence}
    paired = {f.product_id for f in analysis.findings if f.kind == "sales"
              and f.product_id in inventory and set(f.evidence) == {"units", "revenue_inr"}}
    for finding in analysis.findings:
        report = finding.report
        if report and report.ranking and report.ranking.entity in selected:
            spec = report.ranking
            for row in report.rows:
                key = (spec.entity, getattr(row, spec.entity))
                parents[key] = f"{key[1]} ({spec.metric.replace('_', ' ')}: {measure(row, spec)})"
    for f in analysis.findings:
        if f.product_id in paired:
            if f.kind == "inventory":
                continue
            if f.kind == "sales" and set(f.evidence) == {"units", "revenue_inr"}:
                lines.append(f"{f.subject} — {f.evidence['units']} units sold, "
                             f"{inr(f.evidence['revenue_inr'])} in revenue. "
                             f"Inventory — {describe(inventory[f.product_id].evidence)}.")
                continue
        if f.report and f.report.ranking and f.report.ranking.entity in selected:
            continue
        if f.report and f.report.ranking and f.report.ranking.per:
            spec = f.report.ranking
            for row in f.report.rows:
                value = measure(row, spec)
                direction = "lowest" if spec.ascending else "highest"
                name = getattr(row, spec.entity)
                if row.product_id in suppliers:
                    name += f" from {suppliers[row.product_id]}"
                grouped.setdefault((spec.per, getattr(row, spec.per)), []).append(
                    f"{direction} {spec.entity} by {spec.metric.replace('_', ' ')}: {name} ({value})")
            continue
        if f.report:
            tab = f.report
            if tab.catalogue_view and tab.rows:
                names = sorted({row.category for row in tab.rows if row.category})
                count = len(tab.rows)
                label = f"{len(names)} " + ("category" if len(names) == 1 else "categories")
                if tab.catalogue_view == "products":
                    label = f"{count} " + ("product" if count == 1 else "products") + " across " + label
                lines.append(f"The catalogue contains {label} — {', '.join(names)}.")
                continue
            if tab.extremes and tab.rows and not tab.truncated:
                shared = {r.category or r.region for r in tab.rows}
                for direction, column in tab.extremes:
                    fn = max if direction == "max" else min
                    extreme = fn(getattr(row, column) for row in tab.rows)
                    names = {r.category or r.region for r in tab.rows if getattr(r, column) == extreme}
                    shared &= names
                    value = f"{extreme:,} units" if column == "units" else inr(extreme)
                    label = {"profit": "gross profit", "units": "sales volume", "revenue": "revenue"}[column]
                    order = "Highest" if direction == "max" else "Lowest"
                    lines.append(f"{order} {label} was {value} for {', '.join(sorted(names))}.")
                lines.append("Met all criteria: " + ", ".join(sorted(shared)) + "." if shared else
                             "No group met all criteria.")
                continue
            if tab.capability == "get_customer_orders" and tab.rows:
                customers = sorted({r.customer for r in tab.rows if r.customer})
                lines.append(f"{len(customers)} customers placed orders. " + ", ".join(customers) + ".")
                continue
            if tab.capability == "get_stock_levels" and tab.rows and not tab.truncated:
                low = sum(r.stock <= r.reorder for r in tab.rows if r.stock is not None and r.reorder is not None)
                excess = sum(r.stock > r.maximum for r in tab.rows if r.stock is not None and r.maximum is not None)
                lines.append(f"Across {len(tab.rows)} products, {low} are at or below reorder level and {excess} exceed maximum stock.")
            display_count = min(10, tab.ranking.limit) if tab.ranking else 3
            for row in tab.rows[:display_count]:
                fact = describe(row.model_dump(exclude_none=True))
                subject = row.product or f.subject
                if tab.ranking:
                    subject = row.product or row.category or row.region or f.subject
                    if row.product_id in suppliers:
                        subject += f" from {suppliers[row.product_id]}"
                    label = "lowest" if tab.ranking.ascending else "highest"
                    metric = tab.ranking.metric.replace("_", " ")
                    scope = ", ".join(filter(None, [tab.region, *tab.categories]))
                    if tab.ranking.metric == "selling_price":
                        lines.append(f"{subject} at {inr(row.price)}.")
                        continue
                    if tab.ranking.metric == "lead_time_days":
                        lines.append(f"{row.supplier} has a lead time of {row.lead_days} days.")
                        continue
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
            if len(tab.rows) > display_count:
                lines.append(f"Showing {display_count} of {len(tab.rows)} returned records. See the table below.")
        else:
            e = f.evidence
            if f.kind in {"comparison", "department"}:
                lines.append(f"{f.subject} — {describe(e)}.")
            elif "ranking" in e:
                if e["rank_by"] == "profit":
                    lines.append(f"{f.subject} ranked {e['rank']} by gross profit ({e['ranking']}) at {inr(e['gross_profit_inr'])}.")
                    continue
                direction = "lowest" if e["ranking"] == "lowest first" else "highest"
                lines.append(f"{f.subject} ranked {e['rank']} ({direction} first) by {e['rank_by']}, "
                             f"with {e['units']} units sold and {inr(e['revenue_inr'])} in revenue.")
            elif "before_delivery" in e:
                lines.append(f"{f.subject} has {e['coverage_days']} days of stock. Delivery is {e['days_to_delivery']} days away "
                             f"({e['delivery_basis']}). Stock could run out first.")
            elif e.get("incoming_in_time") and e.get("shortfall") == 0 and e.get("stockout_risk") == "no":
                need = e["lead_demand"] + e["safety_stock"]
                reason = "Incoming units cover the gap." if e["stock"] < need else "Current stock already covers the requirement."
                lines.append(f"{f.subject} has {e['stock']} units and {e['incoming_in_time']} incoming against a requirement "
                             f"of {need}. No additional order is indicated. {reason}")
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
    for key, label in parents.items():
        children = grouped.pop(key, [])
        lines.append(f"{label} \u2014 {', '.join(children) if children else 'No matching ranked results'}.")
    for key in sorted(grouped):
        lines.append(f"{key[1]} \u2014 {', '.join(grouped[key])}.")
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
    operations = operation_lines(findings)
    if operations:
        return operations + [f"Sales period {decision.period}."]
    grouped_lines = grouped_summary(findings)
    if grouped_lines:
        return [*grouped_lines, f"Sales period {decision.period}."]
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
    lines.extend(f"{f.subject} — {describe(f.evidence)}." for f in findings if f.kind == "department")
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
