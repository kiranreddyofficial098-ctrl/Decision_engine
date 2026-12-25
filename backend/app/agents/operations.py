"""Evaluate a bounded operation DAG over read-only, validated department tables."""
from collections import defaultdict
from decimal import Decimal
from typing import NamedTuple

from app.agents.registry import registry
from app.agents.semantics import needs_supply
from app.schemas.insights import Analysis, Finding, ReportEvidence
from app.schemas.research import START, END, FilterError, Row, Table


CATALOG = "get_product_details"
HISTORY = "get_sales_history"
STOCK = "get_stock_levels"
SUPPLIERS = "get_supplier_details"
INCOMING = "get_incoming_stock"


def reads(req):
    tools = {CATALOG, HISTORY}
    for agent in registry.discover(registry.departments):
        for cap in agent.capabilities:
            if cap.measures.keys() & req.condition_metrics:
                tools.add(cap.name)
    if "inventory" in req.departments:
        tools.update((STOCK, SUPPLIERS))
    if any("supplier" in s.groups for s in req.operations) or req.ranking_for("supplier"):
        tools.add(SUPPLIERS)
    if needs_supply(req):
        tools.update((STOCK, SUPPLIERS, INCOMING))
    return tools


def prepare(req):
    """Check capabilities before discovery, including implicit data owners."""
    if req.filters or set(req.departments) - {"sales","inventory"}:
        req.clarification_question = "Combined operations currently support Sales and Inventory with standard filters. Which of those records should I use?"
        return
    if any(r.entity not in {"product","category","region","supplier"} for r in req.rankings):
        req.clarification_question = "This ranking has no shared product or sales dimension. Which product, category, region or supplier should I rank?"
        return
    if needs_supply(req) and (req.customer or req.region):
        req.clarification_question = "Replenishment requires company-wide demand. Should I use all customers and regions?"
        return
    req.departments = ["sales"] + (["inventory"] if reads(req) & {STOCK,SUPPLIERS,INCOMING} else [])
    req.requires_dependency_planning = True
    req.workflow_hint = None


class Frame(NamedTuple):
    # Retain the original contributing rows. Never sum an already aggregated total twice.
    facts: list
    rows: list
    groups: tuple
    identity: str | None = "product_id"


def facts_for(tables, regional):
    catalogue = {r.product_id:r for r in tables[CATALOG].rows}
    extras = defaultdict(dict)
    for name in (STOCK,SUPPLIERS):
        if name in tables:
            for row in tables[name].rows:
                extras[row.product_id].update(row.model_dump(exclude_none=True))
    sales = defaultdict(list)
    for row in tables[HISTORY].rows:
        if row.product_id not in catalogue or (regional and not row.region):
            raise FilterError("Sales records are missing a product or region identity.")
        sales[row.product_id].append(row)
    result = []
    for pid, product in catalogue.items():
        info = dict(product_id=pid,product=product.product,category=product.category,
                    brand=product.brand,price=product.price)
        info.update(extras[pid])
        for row in sales[pid]:
            result.append(dict(info,region=row.region,month=row.month,units=row.units,
                               revenue=row.revenue,cost=row.cost,profit=row.profit))
        if not sales[pid] and not regional:
            result.append(dict(info,units=0,revenue=Decimal(0),cost=Decimal(0),profit=Decimal(0)))
    return result


def partition(facts, fields):
    buckets = defaultdict(list)
    for row in facts:
        key = tuple(row.get(k) for k in fields)
        if None in key:
            raise FilterError("Incomplete grouping data for " + ", ".join(fields))
        buckets[key].append(row)
    return buckets


def summarize(rows, keys, start, end):
    result = dict(keys)
    if "product_id" in result:
        for k in ("product","category","brand","price","stock","reorder","safety","maximum","supplier","lead_days"):
            if rows[0].get(k) is not None:
                result[k] = rows[0][k]
    elif "supplier" in result:
        result["lead_days"] = rows[0]["lead_days"]
    for field in ("units","revenue","cost","profit"):
        result[field] = sum(r[field] for r in rows)
    if result["revenue"]:
        result["gross_margin_pct"] = 100 * result["profit"] / result["revenue"]
    if start[:7] != end[:7]:
        before = sum(r["units"] for r in rows if r.get("month")==start[:7])
        if before:
            after = sum(r["units"] for r in rows if r.get("month")==end[:7])
            result["units_change_pct"] = Decimal(100*(after-before))/before
    return result


def apply_step(req, step, source, start, end):
    rank = req.rankings[step.index-1] if step.kind=="rank" else None
    contract = registry.rankers()[rank.entity][1].ranking if rank else None
    groups = tuple("product_id" if g=="product" else g for g in step.groups)
    if step.kind=="filter" and not groups:
        groups = source.groups
    if rank and rank.within and rank.per:
        groups = tuple(dict.fromkeys((*source.groups,*groups)))
    identity = contract.identity if contract else None
    if step.kind == "filter":
        identity = source.identity
    if identity in groups and rank:
        raise FilterError("Cannot rank an entity within itself.")
    conditions = req.conditions if not step.index else req.conditions[step.index-1:step.index]
    measures = registry.measures()
    selected, output = [], []
    for key, members in partition(source.facts, groups).items():
        buckets = partition(members, (identity,) if identity else ())
        candidates = []
        for identifier, records in buckets.items():
            keys = dict(zip(groups,key))
            if identity:
                keys[identity] = identifier[0]
            row = summarize(records,keys,start,end)
            if step.kind=="filter":
                evidence = dict(row, revenue_inr=row["revenue"], safety_stock=row.get("safety"),
                                reorder_level=row.get("reorder"))
                values = {name:evidence.get(m.key) for name,m in measures.items()}
                if not all(c.matches(values) for c in conditions):
                    continue
            candidates.append(row)
        if rank:
            # Grouping is handled above, only sorting and limit belong to the contract.
            candidates = contract.sort(candidates,rank.model_copy(update={"per":None,"within":None}))
        for row in candidates:
            selected.extend(buckets[(row[identity],) if identity else ()])
            for k in ("gross_margin_pct","units_change_pct"):
                if k in row:
                    row[k] = round(row[k],2)
            output.append(Row.model_validate(row))
    if len(output)>600:
        raise FilterError("Operation result exceeds 600 rows. Narrow the scope.")
    return Frame(selected,output,groups,identity)


def evaluate(req,payload,emit):
    tables = {name:Table.model_validate(payload.upstream[tid]) for tid,name in payload.tools.items()}
    if set(tables)!=reads(req) or any(t.truncated for t in tables.values()):
        raise FilterError("Incomplete evidence for the operation plan. Narrow the reporting period or product selection.")
    start,end = req.start_date or START.isoformat(),req.end_date or END.isoformat()
    regional = any("region" in s.groups for s in req.operations) or bool(req.ranking_for("region"))
    frames = [Frame(facts_for(tables,regional),[],())]
    consumers = {s.source for s in req.operations}
    findings, limits, selected = [], [], set()
    for pos,step in enumerate(req.operations,1):
        if emit:
            emit("operation_started",f"O{pos}")
        try:
            result = apply_step(req,step,frames[step.source],start,end)
        except Exception:
            if emit:
                emit("operation_failed",f"O{pos}")
            raise
        frames.append(result)
        if emit:
            emit("operation_completed" if result.rows else "operation_empty",f"O{pos}")
        if pos in consumers:
            continue
        selected.update(r["product_id"] for r in result.facts)
        rank = req.rankings[step.index-1] if step.kind=="rank" else None
        label = {"filter":"Matching results","aggregate":"Sales totals","rank":"Ranking"}[step.kind]
        if rank:
            entity = rank.entity if rank.limit == 1 else {"category":"categories"}.get(rank.entity,rank.entity+"s")
            label = f"{'Lowest' if rank.ascending else 'Top'} {rank.limit} {entity} by {rank.metric.replace('_',' ')}"
        if result.groups:
            label += " per " + " / ".join(result.groups)
        report = ReportEvidence(operation_step=pos,scope=label, rows=result.rows,group_fields=result.groups,
                                ranking=rank,capability=step.kind,categories=req.categories)
        findings.append(Finding(finding_id=f"F{len(findings)+1}",subject=label,kind="report",severity="normal",
                                sources=list(payload.tools),report=report,evidence={"records":len(result.rows)}))
        if not result.rows:
            limits.append(f"{label} returned no matches.")
    methods = ["operations"]
    if needs_supply(req) and selected:
        from app.tools.analysis import calculate
        inputs = {tid:Table.model_validate(payload.upstream[tid]) for tid in payload.tools}
        scoped = {tid:t.model_copy(update={"rows":tuple(r for r in t.rows if r.product_id in selected)}).model_dump()
                  for tid,t in inputs.items() if payload.tools[tid]!=CATALOG}
        supply = calculate(req.model_copy(update={"conditions":[],"rankings":[],"operations":[],"intent":"analysis"}),
                           payload.model_copy(update={"upstream":scoped,"product_sources":{}}), {"replenishment"})
        for f in supply.findings:
            findings.append(f.model_copy(update={"finding_id":f"F{len(findings)+1}"}))
        limits.extend(supply.limitations)
        methods.append("replenishment")
    return Analysis(findings=findings,methods=methods,limitations=limits,period=f"{start} to {end}")
