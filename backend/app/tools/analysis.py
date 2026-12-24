"""Calculations over validated research tables. Never join on a display name."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from math import ceil
import re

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
        if request.intent == "report":
            report = ReportEvidence(**table.model_dump(), capability=tool,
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
                    margin = round(sum(r.profit for r in rows) * 100 / revenue, 2)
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
                        evidence["units_change_pct"] = round((after-before)*100/before, 2)
                        if after < before:
                            severity = "medium"
                    else:
                        limits.append(f"{subject} has zero baseline units. Percentage change is undefined.")
                    if start.day != 1 or (end + timedelta(days=1)).day != 1:
                        limits.append("Growth includes partial calendar months.")
            if pid and (tool == "get_sales_history" or (tool == RANK and "replenishment" in methods)):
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
            if re.search("enough|sufficient|adequate", request.objective, re.I):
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
                        if request.customer or request.region or request.ranking_for('region') or end != END:
                            limits.append("Reordering requires unsegmented sales through the snapshot date.")
                        elif pid not in leads or not incoming_task or row.safety is None:
                            limits.append(f"{pid} lacks supplier, safety or incoming stock evidence.")
                        elif any(not r.expected or date.fromisoformat(r.expected) <= END for r in orders[pid]):
                            limits.append(f"{pid} has overdue or undated deliveries. Verify them before ordering.")
                        else:
                            lead, source = leads[pid]
                            sources.extend([source, incoming_task])
                            evidence.update(replenishment(row, units, days, lead, orders[pid]))
                            if evidence["shortfall"] or evidence["stockout_risk"] == "yes":
                                severity = "high"
                else:
                    limits.append(f"{pid} lacks matching product sales for coverage.")
            add("inventory", row.product or pid, pid, evidence, sources, severity)
        if selected - stocks.keys():
            limits.append("Stock levels missing for one or more ranked products. Excess stock is unknown.")
        if "trend" in methods and re.search("declin|falling|decreas", request.objective, re.I) and re.search(
                "overstock|excess inventory|excess stock", request.objective, re.I):
            declining = {f.product_id for f in findings if f.evidence.get("units_change_pct", 0) < 0}
            matching = declining & {f.product_id for f in findings if f.evidence.get("excess_units")}
            findings = [f for f in findings if f.product_id in matching]
            if not matching:
                limits.append("No confirmed overlap between declining sales and excess inventory.")
        elif "trend" in methods and re.search(r"\b(?:identify|list|find|show|which)\b.*\b(?:declin|falling|decreas)", request.objective, re.I):
            declining = {f.product_id for f in findings if f.evidence.get("units_change_pct", 0) < 0}
            findings = [f for f in findings if f.product_id in declining]
            if not findings:
                limits.append("No product with confirmed declining unit sales was found.")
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
