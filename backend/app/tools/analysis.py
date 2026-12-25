"""Calculations over validated research tables. Never join on a display name."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import ceil
import re

from app.agents.catalogue_views import catalogue_view, project
from app.agents.semantics import trend_filter, supply_screen, aggregate_extremes
from app.agents.ranking import RANK, stock_check
from app.schemas.insights import Analysis, Finding, ReportEvidence
from app.schemas.research import START, END, Table


def replenishment(stock, units, days, lead, orders):
    """Only count confirmed future arrivals within the supplier lead window."""
    rate = Decimal(units) / days
    horizon = END + timedelta(days=lead)
    incoming = 0
    risk = False
    for row in sorted(orders, key=lambda r: r.expected):
        arrival = date.fromisoformat(row.expected)
        if END < arrival <= horizon:
            risk |= stock.stock + incoming < rate * (arrival - END).days
            incoming += row.units
    demand = ceil(Decimal(units) * lead / days)
    available = stock.stock + incoming
    return dict(lead_days=lead, lead_demand=demand, safety_stock=stock.safety,
                incoming_in_time=incoming, shortfall=max(0, demand + stock.safety - available),
                stockout_risk="yes" if risk or available < demand else "no")


def calculate(request, payload, methods):
    start = date.fromisoformat(request.start_date) if request.start_date else START
    end = date.fromisoformat(request.end_date) if request.end_date else END
    days = (end - start).days + 1
    findings, limits = [], []
    screen = supply_screen(request)
    values = defaultdict(dict)
    if request.conditions:
        from app.agents.registry import registry
        owners = {c.name: c.measures for a in registry.discover(request.departments)
                  for c in a.capabilities if c.measures}

    def observe(pid, tool, raw):
        for name, measure in owners.get(tool, {}).items():
            if name in request.condition_metrics:
                values[pid][name] = raw.get(measure.key)
    sales, stocks, leads = {}, {}, {}
    orders = defaultdict(list)
    incoming_task = None
    horizon = re.search(r"(?:next|coming|project for)\s+(\d+)\s+days?", request.objective, re.I)
    projection = int(horizon[1]) if horizon else 30
    if not 1 <= projection <= 365:
        limits.append("Projection requires a horizon of 1 to 365 days.")
        projection = None

    def add(kind, subject, pid, evidence, sources, severity="normal", report=None):
        findings.append(Finding(finding_id=f"F{len(findings)+1}", kind=kind, subject=subject,
                                product_id=pid, evidence=evidence, report=report,
                                capability=payload.tools[sources[0]], sources=list(dict.fromkeys(sources)),
                                severity=severity))

    # Scope each dependent table independently. An unrelated total or breakdown
    # must survive even when another branch returns an empty product selection.
    sources = payload.product_sources
    if sources is None:  # standalone analysis without a dispatch plan
        rank_id = next((tid for tid, name in payload.tools.items() if name == RANK), None)
        sources = {tid: rank_id for tid, name in payload.tools.items()
                   if rank_id and name == "get_stock_levels" and stock_check(request)}
    selected = set()
    for tid, data in payload.upstream.items():
        table = Table.model_validate(data)
        tool = payload.tools[tid]
        if tid in sources and tool == "get_stock_levels":
            source = Table.model_validate(payload.upstream[sources[tid]])
            ids = {r.product_id for r in source.rows if r.product_id} if not source.truncated else set()
            selected.update(ids)
            table = table.model_copy(update={"rows": tuple(r for r in table.rows if r.product_id in ids)})
        if request.intent == "report" or (table.ranking and any(r.per for r in request.rankings)):
            view = catalogue_view(request) if tool == "get_product_details" else None
            if view:
                table = project(table, view)
            report = ReportEvidence(**table.model_dump(), capability=tool, catalogue_view=view,
                                    extremes=aggregate_extremes(request.objective) if not table.ranking and tool in
                                    ("get_category_sales", "get_regional_sales") else (),
                                    region=request.region if request.region and tool in {
                                        "get_top_selling_products", "get_sales_history", "get_revenue",
                                        "get_category_sales", "get_regional_sales", "get_customer_orders"
                                    } else None, categories=request.categories)
            if table.truncated:
                limits.append(f"{tid} is truncated. Only returned rows are available.")
            if not table.rows:
                limits.append(f"{tid} returned no matching records.")
            single = table.rows[0] if len(table.rows) == 1 else None
            add("report", tool.removeprefix("get_").replace("_", " ").capitalize(),
                single.product_id if single else None, dict(records=len(table.rows)), [tid], report=report)
            continue
        if table.truncated:
            limits.append(f"{tid} is truncated. Excluded from calculations.")
            continue
        if table.scope == "No matching upstream products":
            limits.append(f"{tid} skipped because its product selection was empty.")
            continue
        if tool == "get_incoming_stock":
            incoming_task = tid
        if not table.rows and tool != "get_incoming_stock":
            limits.append(f"{tid} returned no matching records.")
        groups = defaultdict(list)
        for row in table.rows:
            pid = row.product_id
            if request.conditions and pid and row.stock is None and row.revenue is None:
                observe(pid, tool, row.model_dump())
            if row.stock is not None and pid:
                stocks[pid] = (row, tid)
            if row.lead_days is not None and pid:
                leads[pid] = (row.lead_days, tid)
            if tool == "get_incoming_stock" and pid:
                orders[pid].append(row)
            if row.revenue is not None and row.units is not None:
                groups[pid or row.category or row.region or row.customer or "All sales"].append(row)
        for position, (key, rows) in enumerate(groups.items(), 1):
            pid = rows[0].product_id
            subject = rows[0].product or key
            units = sum(r.units for r in rows)
            revenue = sum(r.revenue for r in rows)
            evidence = dict(units=units, revenue_inr=float(revenue))
            spec = table.ranking or (request.ranking_for("product") if tool == RANK else None)
            if spec:
                evidence.update(rank_entity=spec.entity, rank_by=spec.metric,
                                ranking="lowest first" if spec.ascending else "highest first", rank=position)
                if spec.metric == "profit":
                    evidence["gross_profit_inr"] = float(sum(r.profit for r in rows))
            severity = "normal"
            if "margin" in methods:
                if revenue and all(r.profit is not None for r in rows):
                    exact_margin = sum(r.profit for r in rows) * 100 / revenue
                    margin = round(exact_margin, 2)
                    evidence["gross_margin_pct"] = float(margin)
                    if margin < 0:
                        severity = "high"
                else:
                    limits.append(f"{subject} has no calculable gross margin.")
            if "trend" in methods and tool != "get_top_selling_products":
                monthly = defaultdict(int)
                for r in rows:
                    if r.month:
                        monthly[r.month] += r.units
                first, last = start.strftime("%Y-%m"), end.strftime("%Y-%m")
                if first == last or not monthly:
                    limits.append("Growth requires at least two months of monthly sales.")
                else:
                    before, after = monthly[first], monthly[last]
                    evidence.update(first_month=first, first_units=before, last_month=last, last_units=after)
                    if before:
                        exact_growth = Decimal(after-before)*100/before
                        evidence["units_change_pct"] = float(round(exact_growth, 2))
                        if after < before:
                            severity = "medium"
                    else:
                        limits.append(f"{subject} has zero baseline units. Percentage change is undefined.")
                    if start.day != 1 or (end + timedelta(days=1)).day != 1:
                        limits.append("Growth includes partial calendar months.")
            if request.conditions and pid:
                raw = dict(evidence, revenue_inr=revenue)
                if "gross_margin_pct" in evidence:
                    raw["gross_margin_pct"] = exact_margin
                if "units_change_pct" in evidence:
                    raw["units_change_pct"] = exact_growth
                observe(pid, tool, raw)
            if pid and (tool == "get_sales_history" or (tool == RANK and "replenishment" in methods)):
                if tool == "get_sales_history" or pid not in sales:
                    sales[pid] = (units, tid)
                if "projection" in methods and projection:
                    evidence.update(forecast_days=projection, projected_units=ceil(units*projection/days))
            add("sales", subject, pid, evidence, [tid], severity)

    if request.intent != "report":
        if "projection" in methods and not sales:
            limits.append("Projection needs sales grouped by product.")
        if "coverage" in methods and not stocks and "replenishment" not in methods:
            limits.append("Coverage requires current stock and matching product sales.")
        for pid, (row, tid) in stocks.items():
            evidence = dict(stock=row.stock, reorder_level=row.reorder, maximum=row.maximum)
            severity = "normal"
            if request.conditions:
                if row.safety is not None:
                    evidence["safety_stock"] = row.safety
                observe(pid, payload.tools[tid], evidence)
            if (pid in selected and any(r.per for r in request.rankings)) or re.search("enough|sufficient|adequate", request.objective, re.I):
                evidence["above_reorder_level"] = "yes" if row.stock > row.reorder else "no"
            if row.stock <= row.reorder:
                severity = "high"
                evidence["below_reorder_by"] = row.reorder - row.stock
            if pid in selected:
                evidence.update(excess_stock="yes" if row.stock > row.maximum else "no",
                                excess_units=max(0, row.stock - row.maximum))
            if row.stock > row.maximum:
                severity = "medium"
                evidence["excess_units"] = row.stock-row.maximum
            sources = [tid]
            if "coverage" in methods or "replenishment" in methods:
                if pid in sales:
                    units, source = sales[pid]
                    sources.append(source)
                    evidence.update(daily_units=round(units/days, 3), sample_days=days)
                    if units:
                        evidence["coverage_days"] = round(row.stock*days/units, 2)
                    if "replenishment" in methods:
                        shared_demand = (payload.tools[source] == "get_sales_history" and pid in selected
                                         and request.ranking_for("product"))
                        if request.customer or ((request.region or request.ranking_for("region")) and not shared_demand) or end != END:
                            limits.append("Reordering requires unsegmented sales through the snapshot date.")
                        elif pid not in leads or not incoming_task or row.safety is None:
                            limits.append(f"{pid} lacks supplier, safety or incoming stock evidence.")
                        elif any(not r.expected or date.fromisoformat(r.expected) <= END for r in orders[pid]):
                            limits.append(f"{pid} has overdue or undated deliveries. Verify them before ordering.")
                        else:
                            lead, source = leads[pid]
                            sources.extend([source, incoming_task])
                            evidence.update(replenishment(row, units, days, lead, orders[pid]))
                            if screen == "delivery_risk":
                                next_date = min((date.fromisoformat(o.expected) for o in orders[pid]), default=None)
                                horizon = (next_date - END).days if next_date else lead
                                evidence["delivery_basis"] = str(next_date) if next_date else "estimated lead time"
                                evidence["days_to_delivery"] = horizon
                                evidence["before_delivery"] = "yes" if units * horizon > row.stock * days else "no"
                            if evidence["shortfall"] or evidence["stockout_risk"] == "yes":
                                severity = "high"
                else:
                    limits.append(f"{pid} lacks matching product sales for coverage.")
            add("inventory", row.product or pid, pid, evidence, sources, severity)
        if screen:
            def include(f):
                e = f.evidence
                if screen == "delivery_risk":
                    return e.get("before_delivery") == "yes"
                return (e.get("incoming_in_time", 0) > 0 and not e["shortfall"] and e["stockout_risk"] == "no")
            findings = [f for f in findings if f.kind == "inventory" and include(f)]
            if screen == "delivery_risk":
                findings.sort(key=lambda f: f.evidence["coverage_days"])
            if not findings:
                limits.insert(0, "No confirmed products match the delivery criteria.")
        if selected - stocks.keys():
            limits.append("Stock levels missing for one or more ranked products. Excess stock is unknown.")
        selection = trend_filter(request) if "trend" in methods and not request.conditions else None
        if request.conditions:
            matching = set()
            missing = 0
            for pid, raw in values.items():
                observed = {key: raw.get(key) for key in request.condition_metrics}
                if None in observed.values():
                    missing += 1
                elif all(condition.matches(observed) for condition in request.conditions):
                    matching.add(pid)
            findings = [f for f in findings if f.product_id in matching]
            if missing:
                limits.append(f"{missing} products excluded due to missing comparison data.")
            if not matching:
                limits.insert(0, "No confirmed products match all conditions.")
        if selection:
            direction, condition = selection
            matching = {f.product_id for f in findings if f.kind == "sales"
                        and direction * f.evidence.get("units_change_pct", 0) > 0}
            if condition:
                key = "below_reorder_by" if condition == "low" else "excess_units"
                matching &= {f.product_id for f in findings if f.kind == "inventory" and key in f.evidence}
            findings = [f for f in findings if f.product_id in matching]
            if not matching:
                trend = "rising" if direction > 0 else "declining"
                stock = f" and {condition} stock" if condition else ""
                limits.insert(0, f"No confirmed products with {trend} unit sales{stock}.")
        if "replenishment" in methods and not stocks:
            limits.append("No stock levels available to assess replenishment.")
        if not findings and not limits:
            limits.append("Insufficient comparable sales or stock evidence.")
    if "compare_products" in methods:
        grouped = defaultdict(dict)
        for f in findings:
            if f.product_id:
                grouped[f.product_id][f.kind] = f
        findings.clear()
        for pid, parts in grouped.items():
            sale, stock = parts.get("sales"), parts.get("inventory")
            if not sale or not stock:
                limits.append(f"{pid} is missing sales or inventory evidence. Comparison is incomplete.")
            available = [part for part in (sale, stock) if part]
            values = {k: v for part in available for k, v in part.evidence.items()}
            sources = [tid for part in available for tid in part.sources]
            add("comparison", available[0].subject, pid, values, sources,
                min((part.severity for part in available), key=["high", "medium", "normal"].index))
        if len(grouped) < 2:
            limits.append("Fewer than two distinct products were available for comparison.")
    for index, finding in enumerate(findings, 1):
        if finding.finding_id != f"F{index}":
            findings[index-1] = finding.model_copy(update={"finding_id": f"F{index}"})
    return Analysis(methods=sorted(methods), findings=findings, limitations=list(dict.fromkeys(limits)),
                    period=f"{start} to {end}")
