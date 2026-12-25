"""Shared interpretation of scope and evidence. Keep textual fallbacks here."""
import re
from app.agents.ranking import RANK, WORDS, NUMBERS, stock_check

STOCK = "get_stock_levels"
SUPPLY = (STOCK, "get_supplier_details", "get_incoming_stock")
SUPPLY_PATTERN = r"\b(?:replenish\w*|restock\w*|reorder(?![ _-]level)\w*|stockouts?|run out|inventory risk)\b"


MEASURE_TERMS = {
    "profit": "profit", "gross profit": "profit", "revenue": "revenue",
    "sales revenue": "revenue", "sales volume": "units", "units sold": "units",
    "unit sales": "units", "units": "units", "quantity sold": "units",
}
EXTREME = re.compile(
    r"\b(highest|lowest|least|most|greatest|fewest|maximum|minimum|largest|smallest)\s+("
    + "|".join(sorted(MEASURE_TERMS, key=len, reverse=True)) + r")\b(?!\s+margin)", re.I)


def aggregate_extremes(text):
    """Independent extrema on different measures of the same population."""
    axes = {("min" if order.lower() in ("lowest", "least", "fewest", "minimum", "smallest") else "max",
             MEASURE_TERMS[metric.lower()]) for order, metric in EXTREME.findall(text)}
    return sorted(axes) if len({key for _, key in axes}) > 1 else []


def extreme_dimension(text):
    """Leave nested selections and multiple populations to the planner."""
    if not aggregate_extremes(text):
        return None
    if re.search(r"\b(?:products?|items?|customers?|suppliers?|stock|inventory|reorder|recommend\w*|"
                 r"monthly|quarterly|each|every|per|top|bottom|among|within|margin|separately|independently)\b|[%<>]", text, re.I):
        return None
    groups = [name for name, pattern in (("category", r"\bcategor(?:y|ies)\b"), ("region", r"\bregions?\b"))
              if re.search(pattern, text, re.I)]
    return groups[0] if len(groups) == 1 else None


def ground_extremes(text, data):
    """Verify model-proposed rankings against the original read request."""
    if (not isinstance(data, dict) or data.get("intent") not in ("report", "analysis")
            or data.get("departments") != ["sales"] or data.get("conditions")
            or data.get("write_action") or data.get("order_quantity") is not None
            or data.get("clarification_question")):
        return
    dimension = extreme_dimension(text)
    if not dimension:
        return
    from app.agents.registry import registry
    owner = registry.rankers().get(dimension)
    if not owner or owner[1].requires_ranking:
        return
    metrics = {column: name for name, column in owner[1].ranking.metrics.items()}
    axes = aggregate_extremes(text)
    if not all(column in metrics for _, column in axes):
        return
    # Truncating the group table would lose potential winners on other measures.
    data.update(intent="report", objective=text.strip(), rankings=[], monthly=False,
                metrics=list(dict.fromkeys(metrics[column] for _, column in axes)),
                population="independent", requires_dependency_planning=False, workflow_hint=None)


def supply_screen(request):
    """Two evidence questions about deliveries, separate from buying advice."""
    text = request.objective.lower()
    if re.search(r"stock.?out|run out|deplet", text) and re.search(r"arrival|deliver|incoming", text):
        return "delivery_risk"
    if re.search(r"incoming|in transit|on order", text) and re.search(r"unnecessary|sufficient|avoid|enough|covered", text):
        return "incoming_cover"
    return None


def needs_supply(request):
    return request.intent in {"analysis", "recommendation"} and bool(
        supply_screen(request) or re.search(SUPPLY_PATTERN, request.objective, re.I)
        or set(request.metrics) & {"replenishment", "reorder_quantity", "stockout_risk"})


def subset_hint(request):
    """Ask the planner to resolve a relational filter, never infer its direction from word order."""
    return bool(re.search(
        r"\b(?:products?|items?|models?|skus?)\s+(?:with|without|whose|that|which|having|where)\b"
        r"|\b(?:those|these|their|resulting|matching)\s+(?:products?|items?|sales|prices?|stock|suppliers?)\b",
        request.objective, re.I))


STOCK_SUBSETS = {
    "get_overstocked_products": (r"overstocked|excess[ -](?:stock|inventory)", "gt", "max_stock_level"),
    "get_low_stock_products": (r"low[ -]stock", "lte", "reorder_level"),
}


def stock_subset(text):
    matches = [name for name, (pattern, _, _) in STOCK_SUBSETS.items()
               if re.search(rf"\b(?:{pattern}) (?:products?|items?|skus?)\b", text, re.I)]
    return matches[0] if len(matches) == 1 else None


def explicit_ranking(message):
    # Period lengths are not result limits. Preserve counts, ordering and group requests.
    text = re.sub(r"\b(?:(?:last|past|previous)\s+)?\d+\s+(?:days?|weeks?|months?|years?|quarters?)\b",
                  "", message, flags=re.I)
    return re.search(rf"\d|\b(?:{WORDS}|{'|'.join(NUMBERS)}|rank\w*|sort\w*|order\w*|prioriti\w*|"
                 r"limit\w*|first|last|single|each|per|every|maximum|minimum|"
                 r"fastest|slowest|largest|smallest|greatest|steepest|biggest|strongest|weakest)\b", text.strip(" .?!"), re.I)


def ground_unranked_advice(message, data):
    """Separate decision inputs from explicit requests to rank or filter products."""
    if (data.get("intent") not in ("analysis", "recommendation", "report")
            or data.get("write_action") or data.get("order_quantity") is not None
            or explicit_ranking(message)):
        return
    ranks = data.get("rankings") or []
    if not isinstance(ranks, list) or not all(isinstance(r, dict) for r in ranks):
        return
    policy = (re.search(r"\b(?:procurement|purchasing|replenishment|restocking|reordering)\b", message, re.I)
              and re.search(r"\b(?:should|recommend|suggest|advise|attention|urgency|urgent)\b", message, re.I)
              and re.search(r"\b(?:demand|sales)\b", message, re.I)
              and re.search(r"\b(?:inventory|stock)\b", message, re.I)
              and re.search(r"\blead[ -]times?\b", message, re.I))
    if policy and not re.search(r"[<>=%]|\b(?:below|above|under|low|high|only|excess|long|short|"
                                r"custom|specific|thresholds?|separately|compare|versus|also|by region|by category)\b",
                                message, re.I):
        question = data.get("clarification_question")
        if question and (not isinstance(question, str) or not re.search(r"threshold|rank|weight", question, re.I)):
            return
        if not data.get("conditions") and not any(r.get("per") or r.get("within") for r in ranks):
            data.update(intent="recommendation", objective=message.strip(), workflow_hint="replenishment",
                        departments=["sales", "inventory"], metrics=["replenishment"], rankings=[],
                        clarification_question=None, population="independent", requires_dependency_planning=False)
            return
    if (not data.get("conditions") or data.get("clarification_question")
            or len(ranks) != 1 or ranks[0].get("entity") != "product"
            or ranks[0].get("per") or ranks[0].get("within")
            or not re.search(r"\b(?:recommend|suggest|advise)\b", message, re.I)):
        return
    data.update(intent="recommendation", objective=message.strip(), rankings=[],
                population="independent", requires_dependency_planning=False)


def ground_ranked_advice(message, data):
    """Inventory policies apply to ranked winners unless an explicit screen comes first."""
    ranks = data.get("rankings")
    if (data.get("intent") not in ("report", "analysis", "recommendation")
            or not isinstance(ranks, list) or data.get("clarification_question")
            or not any(isinstance(r, dict) and r.get("entity") == "product" for r in ranks)
            or not re.search(r"\b(?:replenish\w*|restock\w*|reorder\w*)\b", message, re.I)):
        return
    if re.search(r"[<>=%]|\b(?:below|above|under|over(?! the last)|less|more|only|threshold|safety|low|"
                 r"overstock\w*|excess|out of stock|reorder[ -](?:point|level)|at least|at most)\b", message, re.I):
        return
    conditions = data.get("conditions")
    if not conditions or not isinstance(conditions, list) or not all(
            isinstance(c, dict) and c.get("metric") == "current_stock"
            and c.get("operator") in ("lt", "lte") and c.get("value") is None
            and c.get("reference_metric") in ("reorder_level", "safety_stock") for c in conditions):
        return
    data.update(intent="recommendation", conditions=[], population="subset", requires_dependency_planning=True)


def ground_ranked_subset(message, data):
    """A supported inventory selector can enforce its own exact comparison before ranking."""
    ranks = data.get("rankings")
    if (data.get("intent") not in ("report", "analysis") or data.get("clarification_question")
            or not isinstance(ranks, list) or len(ranks) != 1 or not isinstance(ranks[0], dict)
            or ranks[0].get("entity") != "product" or ranks[0].get("per") or ranks[0].get("within")):
        return
    objective = data.get("objective")
    if not isinstance(objective, str):
        return
    selector = stock_subset(message) or stock_subset(objective)
    if (not selector or re.search(r"\b(?:separately|independently|or)\b", message, re.I)
            or re.search(SUPPLY_PATTERN, objective, re.I)):
        return
    conditions = data.get("conditions")
    if conditions:
        _, op, ref = STOCK_SUBSETS[selector]
        expected = dict(metric="current_stock", operator=op, reference_metric=ref)
        if conditions not in ([expected], [dict(expected, value=None)]):
            return
        data["conditions"] = []
    if stock_subset(objective) != selector:
        data["objective"] = message.strip()
    data.update(population="subset", requires_dependency_planning=True)


def inventory_selector(request):
    if not request.ranking_for("product") or request.conditions or needs_supply(request):
        return None
    return stock_subset(request.objective)


def ground_supplier_lookup(message, data):
    """A product's supplier is an attribute, unless the user ranks suppliers too."""
    ranks = data.get("rankings")
    if (data.get("intent") not in ("report", "analysis") or data.get("supplier")
            or not isinstance(ranks, list) or not all(isinstance(r, dict) for r in ranks)
            or not any(r.get("entity") == "product" for r in ranks)):
        return
    if not re.search(r"\b(?:(?:their|its|each product's|the corresponding|respective) (?:primary )?suppliers?|"
                     r"who supplies (?:them|it|each)|suppliers? (?:of|for) (?:each|those|these|the))\b", message, re.I):
        return
    if re.search(r"\b(?:rank|sort|order|compare) (?:their |the |its )?suppliers?\b|"
                 r"\b(?:fastest|slowest|shortest|longest|quickest)\b|"
                 r"\b(?:top|bottom|best|worst|highest|lowest) (?:\w+ ){0,3}suppliers?\b|"
                 r"\bsuppliers? by\b", message, re.I):
        return
    data["rankings"] = [r for r in ranks if r.get("entity") != "supplier"]
    question = data.get("clarification_question")
    # A requested attribute is supplied by the lookup, not a missing vendor constraint.
    if (isinstance(question,str) and re.search(r"\bsuppliers?\b",question,re.I)
            and re.search(r"\b(names?|ids?|identifiers?)\b",question,re.I)
            and not re.search(r"\b(which period|dates?|when|regions?|category|metric|quantity|filter)\b",question,re.I)
            and not re.search(r"\b(?:supplied by|from (?:a |the )?(?:supplier|vendor)|specific supplier)\b",message,re.I)):
        data["clarification_question"] = None
    if isinstance(data.get("objective"), str) and not re.search(r"\bsuppli(?:er|ers|es)\b", data["objective"], re.I):
        data["objective"] += " and identify their suppliers"
    data.update(population="subset", requires_dependency_planning=True)


def supplier_lookup(request):
    return bool(request.ranking_for("product") and not needs_supply(request) and
                re.search(r"\bsuppli(?:er|ers|es)\b", request.objective, re.I) and not request.supplier)


def required_pairs(request, tasks):
    """Catch common false negatives without serializing independent comparisons."""
    text = request.objective.lower()
    ids = {t.capability: t.task_id for t in tasks}
    pairs = []
    selector = inventory_selector(request)
    if selector in ids and RANK in ids:
        pairs.append((ids[selector], ids[RANK]))
    if supplier_lookup(request) and RANK in ids and "get_supplier_details" in ids:
        pairs.append((ids[RANK], ids["get_supplier_details"]))
    if needs_supply(request) and RANK in ids and (request.ranking_for("category") or not re.search("independently|separately", text)):
        pairs.extend((ids[RANK], ids[name]) for name in SUPPLY if name in ids)
    if RANK in ids and STOCK in ids and stock_check(request):
        pairs.append((ids[RANK], ids[STOCK]))

    if RANK in ids and request.ranking_for("product") and (request.ranking_for("product").per or needs_supply(request)):
        if "get_sales_history" in ids:
            pairs.append((ids[RANK], ids["get_sales_history"]))

    # A period after "for" does not imply a product filter.
    sales_filter = re.search(
        r"(?:sales|revenue|profit|units sold)(?: history)? (?:of|for|from|among) "
        r"(?:(?:all|the|those|products?|items?|that|are|with|currently|at|or|have|which) )*"
        r"(low.stock|below|overstock|excess inventory|top|best|bottom|lowest|worst|highest)", text)
    source = None
    if sales_filter:
        term = sales_filter[1]
        if term in ("top", "best", "bottom", "lowest", "worst", "highest"):
            source = RANK
        elif term in ("overstock", "excess inventory"):
            source = "get_overstocked_products"
        else:
            source = "get_low_stock_products"
    elif re.search(r"(?:low.stock|below.*reorder).*their .*sales", text):
        source = "get_low_stock_products"
    elif RANK in ids and re.search(r"their .*sales|their .*trend", text):
        source = RANK
    if source in ids:
        for name in ("get_sales_history", "get_revenue"):
            if name in ids:
                pairs.append((ids[source], ids[name]))
    return list(dict.fromkeys(pairs))




def complex_goal(request):
    return request.intent == "recommendation" or (
        len(request.departments) == 1 and re.search(r"\b(and|plus)\b|[,;&]", request.objective, re.I))


def extra_measures(request):
    text = request.objective
    if any(r.within for r in request.rankings):
        # Combined is a scope qualifier unless it introduces another aggregate.
        text = re.sub(r"\bcombined\b(?!\s+(?:sales|revenue|profit|units|total))", "", text, flags=re.I)
    return needs_supply(request) or re.search(r"\b(also|total|combined|separately)\b", text, re.I)


def trend_filter(request):
    """Return direction and optional stock constraint for a product search."""
    text = request.objective.casefold()
    if not (re.search(r"\b(sales|demand|units sold)\b", text) or "sales_growth" in request.metrics):
        return None
    up = bool(re.search(r"\b(rising|increas\w*|growing)\b", text))
    down = bool(re.search(r"\b(declin\w*|falling|decreas\w*)\b", text))
    if up == down or re.search(r"\b(separately|independently|versus|or)\b", text):
        return None
    low = "low_stock" in request.metrics or re.search(r"low.stock|below.*reorder", text)
    excess = "excess_inventory" in request.metrics or re.search(r"overstock|excess inventory|excess stock", text)
    if not (low or excess or re.search(r"\b(identify|list|find|show|which)\b", text)):
        return None
    return (1 if up else -1, "low" if low else "excess" if excess else None)


def objectives(request):
    goals = set(request.metrics)
    if request.conditions:
        goals.update(request.condition_metrics)
    if {"inventory", "sales"}.intersection(request.departments):
        if request.conditions and "sales" in request.departments and (goals & {"units_sold", "revenue", "sales_growth", "gross_margin"}
                or re.search(r"\bsales\b", request.objective, re.I)):
            goals.add("demand_history")
        if supplier_lookup(request):
            goals.add("supplier_lookup")
        if needs_supply(request):
            goals.add("replenishment")
            if not request.ranking_for("product") or request.ranking_for("product").per or request.region or request.ranking_for("region"):
                goals.add("demand_history")
        if re.search(r"\b(coverage|growth|forecast|projected demand)\b", request.objective, re.I):
            goals.add("demand_history")
        if (stock_check(request) and not inventory_selector(request)) or "coverage" in request.objective.lower():
            goals.add("stock_check")
    return goals


def scope(request):
    if request.conditions:
        return "independent"
    if request.population == "subset" or any(r.within for r in request.rankings):
        return "subset"
    if stock_check(request) or supplier_lookup(request) or inventory_selector(request):
        return "subset"
    if request.population == "independent":
        return "independent"
    if len(request.departments) > 1 and subset_hint(request):
        return "subset"
    return "uncertain" if request.requires_dependency_planning else "independent"


def rejection(cap, request):
    if cap.permission != "read" or not cap.handler:
        return "unavailable for reads"
    if cap.intents and request.intent not in cap.intents:
        return f"requires an intent in {cap.intents}"
    if cap.requires_ranking and not request.ranking_for(cap.ranking.entity):
        return f"requires a {cap.ranking.entity} ranking"
    extras = {f.name for f in request.filters}
    missing = [key for key in cap.requires_filters if key not in extras and not getattr(request, key, None)]
    if missing:
        return f"requires filters {missing}"
    return None


def eligible(cap, request):
    return rejection(cap, request) is None


def required_evidence(agent, request):
    goals = objectives(request)
    dimension = extreme_dimension(request.objective) if request.intent == "report" and not request.rankings else None
    return {c.name for c in agent.capabilities if goals.intersection(c.required_for)
            or (dimension and c.ranking and c.ranking.entity == dimension)
            or request.condition_metrics.intersection(c.measures)
            or (c.ranking and request.ranking_for(c.ranking.entity))}
