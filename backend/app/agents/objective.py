"""Normalize request semantics and guard against missing constraints before planning."""
import re

from app.agents.ranking import normalize_rankings, ranked, stock_check
from app.agents.registry import registry
from app.agents.semantics import (SUPPLY_PATTERN, trend_filter, supplier_lookup,
                                  inventory_selector, supply_screen, extreme_dimension, scope)


def normalize_objective(request, message):
    """Resolve business semantics first, then derive dependency metadata once."""
    if request.operations or request.intent not in {"analysis", "report", "recommendation"} or request.clarification_question:
        return
    _normalize_read(request, message)
    if (request.intent == "analysis" and not request.clarification_question
            and not (request.metrics or request.rankings or request.conditions)
            and "perform" in request.objective.lower()):
        request.clarification_question = "Which measure should I use, such as declining sales, low margins or excess inventory?"
    if not request.clarification_question:
        request.population = scope(request)
        request.requires_dependency_planning = request.population != "independent"


def _normalize_read(request, message):
    text = request.objective.lower()
    if (extreme_dimension(text) and not request.rankings and not request.conditions
            and request.departments == ["sales"] and request.intent in ("report", "analysis")):
        request.intent = "report"
        request.monthly = False
        request.population = "independent"
        request.requires_dependency_planning = False
        return
    if supply_screen(request) and not request.rankings:
        request.intent = "analysis"
        request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
        request.population = "independent"
        request.requires_dependency_planning = False
    if request.conditions:
        # A product filter determines membership, not which columns the user wants.
        # The model may retain only the filter in its rewritten objective.
        if request.intent == "analysis" and "inventory" in request.departments:
            sales_fields = set(request.metrics) & {"units_sold", "revenue", "sales_growth", "gross_margin"}
            requested = re.search(
                r"\b(?:show|include|display|list|report|give|provide|with|and)\s+"
                r"(?:(?:me|their|its|the|each|product|total|delivered|historical)\s+)*"
                r"(?:sales|units sold|revenue)\b", message, re.I)
            if sales_fields or requested:
                if "sales" not in request.departments:
                    request.departments.append("sales")
                if requested:
                    request.metrics = list(dict.fromkeys([*request.metrics, "units_sold", "revenue"]))
        if re.search(r"\b(or|separately|independently)\b", text):
            request.clarification_question = "Can I filter products that meet all these conditions together?"
            return
        trend = trend_filter(request)
        if trend:
            _, stock = trend
            needed = {"sales_growth"}
            if stock:
                needed.update(("current_stock", "reorder_level" if stock == "low" else "max_stock_level"))
            if not needed.issubset(request.condition_metrics):
                request.clarification_question = "Which sales change and stock threshold should I apply together?"
                return
        request.population = "independent"
        request.requires_dependency_planning = False
    normalize_rankings(request, message)
    if request.clarification_question:
        return
    available = registry.rankers()
    for spec in request.rankings:
        department, _ = available[spec.entity]
        if department not in request.departments:
            request.departments.append(department)
    if supplier_lookup(request) or inventory_selector(request):
        request.departments = list(dict.fromkeys([*request.departments, "inventory"]))
    grouped = [spec for spec in request.rankings if spec.per]
    if grouped:
        full = text + " " + message.lower()
        inventory = "inventory" in request.departments or re.search(r"\b(stock|inventory|reorder|replenish\w*|restock\w*)\b", full)
        if supplier_lookup(request) and not re.search(r"\b(?:stock|inventory)\b", full):
            request.intent = "report"
        elif inventory:
            product = request.ranking_for("product")
            if not product or not product.per:
                request.clarification_question = "Which products should I select in each group before checking inventory?"
                return
            if re.search(r"\b(?:local|regional|per.region|each region.s) (?:stock|inventory)\b", full):
                request.clarification_question = "Only company-wide inventory is available. Should I check that for each regional winner?"
                return
            request.departments = list(dict.fromkeys([*request.departments, "inventory"]))
            request.intent = "recommendation" if re.search(SUPPLY_PATTERN, full) or request.intent == "recommendation" else "analysis"
            if re.search(SUPPLY_PATTERN, full) and not re.search(SUPPLY_PATTERN, text):
                request.objective += " and review replenishment"
        elif request.intent != "report":
            request.clarification_question = "Would you like a grouped sales report or a stock check for the ranked products?"
            return
    if grouped:
        return
    if not {"sales", "inventory"}.intersection(request.departments):
        return
    if any(spec.within for spec in request.rankings):
        if re.search(r"reorder|replenish|restock", message + " " + text, re.I):
            request.intent = "recommendation"
            request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
            if not re.search(r"reorder|replenish|restock", text):
                request.objective += " and check whether to reorder"
    if len(request.products) >= 2 and re.search(r"compar|versus|\bvs\b", text) and re.search(
            r"sales|profit|margin|revenue", text) and re.search("stock|inventory", text):
        if request.intent == "report":
            request.intent = "analysis"
        request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
    if re.search(SUPPLY_PATTERN, text) or "coverage" in text:
        request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
    if trend_filter(request):
        request.monthly = True
        if request.intent == "report":
            request.intent = "analysis"
    if request.intent == "report" and re.search(r"growth|margin|forecast|projected demand|coverage|declining sales", text):
        request.intent = "analysis"
    ranking = ranked(request)
    if (ranking and stock_check(request) and request.intent == "report"
            and re.search("excess|overstock|enough|sufficient|adequate", text)):
        request.intent = "analysis"
    if (ranking and re.search(r"stock|inventory", text)) or (
            re.search(r"low.stock|below.*reorder|overstock", text)
            and re.search(r"\b(?:sales|revenue|profit)\b", text)):
        request.departments = list(dict.fromkeys([*request.departments, "sales", "inventory"]))
