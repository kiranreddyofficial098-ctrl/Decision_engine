"""Normalize request semantics and guard against missing constraints before planning."""
import re

from app.agents.ranking import RANK, normalize_rankings, ranked, stock_check
from app.agents.registry import registry
from app.agents.workflows import CATEGORY, SUPPLY, SUPPLY_PATTERN, needs_supply


def normalize_objective(request, message):
    if request.intent not in {"analysis", "report", "recommendation"} or request.clarification_question:
        return
    text = request.objective.lower()
    normalize_rankings(request, message)
    if request.clarification_question:
        return
    available = registry.rankers()
    for spec in request.rankings:
        department, _ = available[spec.entity]
        if department not in request.departments:
            request.departments.append(department)
    if any(spec.within for spec in request.rankings):
        request.requires_dependency_planning = True
        if re.search(r"\b(each|per category)\b", message, re.I):
            request.clarification_question = "I can rank across combined results. Would you like one combined ranking?"
            return
        if re.search(r"reorder|replenish|restock", message + " " + text, re.I):
            request.intent = "recommendation"
            request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
            request.requires_dependency_planning = True
            if not re.search(r"reorder|replenish|restock", text):
                request.objective += " and check whether to reorder"
    if len(request.products) >= 2 and re.search(r"compar|versus|\bvs\b", text) and re.search(
            r"sales|profit|margin|revenue", text) and re.search("stock|inventory", text):
        if request.intent == "report":
            request.intent = "analysis"
        request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
    if re.search(SUPPLY_PATTERN, text) or "coverage" in text:
        request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
    if request.intent == "report" and re.search(r"growth|margin|forecast|projected demand|coverage|declining sales", text):
        request.intent = "analysis"
    ranking = ranked(request)
    if ranking:
        if stock_check(request):
            request.requires_dependency_planning = True
            if request.intent == "report" and re.search("excess|overstock|enough|sufficient|adequate", text):
                request.intent = "analysis"
    if (ranking and re.search(r"stock|inventory", text)) or (
            re.search(r"low.stock|below.*reorder|overstock", text)
            and re.search(r"\b(?:sales|revenue|profit)\b", text)):
        request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))


def subset_hint(request):
    """Ask the planner to resolve a relational filter, never infer its direction from word order."""
    return bool(re.search(
        r"\b(?:products?|items?|models?|skus?)\s+(?:with|without|whose|that|which|having|where)\b"
        r"|\b(?:those|these|their|resulting|matching)\s+(?:products?|items?|sales|prices?|stock|suppliers?)\b",
        request.objective, re.I))


def required_pairs(request, tasks):
    """Catch common false negatives without serializing independent comparisons."""
    text = request.objective.lower()
    ids = {t.capability: t.task_id for t in tasks}
    pairs = []
    if needs_supply(request) and RANK in ids and (request.ranking_for("category") or not re.search("independently|separately", text)):
        pairs.extend((ids[RANK], ids[name]) for name in SUPPLY if name in ids)
    ranked = "get_top_selling_products"
    stock = "get_stock_levels"
    if ranked in ids and stock in ids and stock_check(request):
        pairs.append((ids[ranked], ids[stock]))

    # A period after "for" does not imply a product filter.
    sales_filter = re.search(
        r"(?:sales|revenue|profit|units sold)(?: history)? (?:of|for|from|among) "
        r"(?:(?:all|the|those|products?|items?|that|are|with|currently|at|or|have|which) )*"
        r"(low.stock|below|overstock|excess inventory|top|best|bottom|lowest|worst|highest)", text)
    source = None
    if sales_filter:
        term = sales_filter[1]
        if term in ("top", "best", "bottom", "lowest", "worst", "highest"):
            source = ranked
        elif term in ("overstock", "excess inventory"):
            source = "get_overstocked_products"
        else:
            source = "get_low_stock_products"
    elif re.search(r"(?:low.stock|below.*reorder).*their .*sales", text):
        source = "get_low_stock_products"
    elif ranked in ids and re.search(r"their .*sales|their .*trend", text):
        source = ranked
    if source in ids:
        for name in ("get_sales_history", "get_revenue"):
            if name in ids:
                pairs.append((ids[source], ids[name]))
    return list(dict.fromkeys(pairs))


