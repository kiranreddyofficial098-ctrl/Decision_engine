"""Shared interpretation of product ranking and stock checks."""
import re

RANK = "get_top_selling_products"  # Keep the existing registered capability ID.
WORDS = r"top|best|highest|most|lowest|bottom|worst|least|fewest"
LOW = r"\b(?:lowest|bottom|worst|least|fewest)\b"


NUMBERS = "one two three four five six seven eight nine ten".split()

def ranking_levels(text, rankers, *, modifiers=None, spans=None):
    """Recover locally explicit constraints without merging unrelated clauses."""
    nouns = {}
    for entity in rankers:
        noun = entity.replace("_", " ")
        plural = noun[:-1] + "ies" if noun.endswith("y") else noun + "s"
        nouns.update({noun: (entity, 1), plural: (entity, None)})
    if "product" in rankers:
        nouns.update(item=("product", 1), items=("product", None),
                     seller=("product", 1), sellers=("product", None))
    pattern = re.compile(
        rf"\b(?:(?P<before>\d+|{'|'.join(NUMBERS)})[ -]+)?(?P<order>{WORDS})[ -]+"
        rf"(?:(?P<count>\d+|{'|'.join(NUMBERS)})[ -]+)?"
        r"(?:(?:highest|lowest|best|worst|selling|performing|profitable|revenue|profit)[ -]+)*"
        rf"(?P<target>{'|'.join(map(re.escape, nouns))})\b")
    text = text.lower()
    matches = list(pattern.finditer(text))
    if spans is not None:
        spans.extend(m.span() for m in matches)
    levels, parents = {}, {}
    for i, match in enumerate(matches):
        entity, count = nouns[match["target"]]
        if modifiers is not None:
            for start in (match.start(),match.start("order")):
                modifiers.add(re.sub(r"[\s_-]+"," ",text[start:match.start("target")]).strip())
        word = match["count"] or match["before"]
        if word:
            count = int(word) if word.isdigit() else NUMBERS.index(word) + 1
        direction = "ascending" if re.fullmatch(LOW, match["order"]) else "descending"
        end = matches[i+1].start() if i+1 < len(matches) else len(text)
        gap = text[match.end():end]
        metric = re.match(r"\s+(?:by|based on) (?:gross )?(profit|revenue|units sold)\b", gap)
        metric = metric[1].replace(" ", "_") if metric else next(
            (m for m in ("profit", "revenue") if m in match[0]), None)
        contract = rankers[entity][1].ranking
        if not metric and re.search(r"\bby sales\b(?! (?:revenue|value))", gap) and "units_sold" in contract.metrics:
            metric = "units_sold"
        if (not metric and contract.default_metric and "selling" in match[0]
                and not re.search(r"\b(?:profit|revenue)\b", gap if len(matches) > 1 else text)):
            metric = contract.default_metric
        levels[entity] = (direction, count, metric)
        if i + 1 < len(matches):
            other = nouns[matches[i+1]["target"]][0]
            if entity != other and re.fullmatch(
                    r"\s*(?:(?:by|based on) (?:gross )?(?:profit|revenue|units sold) )?"
                    r"(?:in|within|across|among|from|of) (?:the )?", gap):
                parents[entity] = other
            elif (entity != other and not re.search(r"\b(and|separately|independently|also)\b", gap)
                  and re.fullmatch(r"(?:within|among|across|in)(?: the)?", text[:match.start()].strip())):
                parents[other] = entity
    return levels, parents


def ground_rank_fields(message, data):
    """Separate explicit ranking modifiers from literal filters and requested totals."""
    ranks = data.get("rankings")
    if (data.get("intent") not in ("report","analysis") or data.get("operations")
            or not isinstance(ranks,list) or not ranks or not all(isinstance(r,dict) for r in ranks)):
        return
    from app.agents.registry import registry
    modifiers = set()
    levels, _ = ranking_levels(message, registry.rankers(), modifiers=modifiers)
    if not levels:
        return
    for field in ("products","categories"):
        if isinstance(data.get(field),list):
            data[field] = [v for v in data[field] if not isinstance(v,str)
                           or re.sub(r"[\s_-]+"," ",v.casefold()).strip() not in modifiers]
    text = message.casefold()
    if data.get("region") and data.get("customer")==data["region"] and not re.search(r"\b(customer|buyer|client)\b",text):
        data["customer"] = None
    # A rank already uses its measure. A further total or threshold requires evidence.
    totals = data.get("totals_by")
    dimensions = set(levels) | ({"region"} if data.get("region") else set())
    if (isinstance(totals,list) and len(totals)==1 and isinstance(totals[0],list) and totals[0]
            and all(isinstance(k,str) and k in dimensions for k in totals[0]) and not re.search(
            r"\b(totals?|sum|aggregate\w*|roll[ -]?ups?|combined|breakdown|summari[sz]\w*|subtotal\w*|by region|by category)\b",text)):
        data["totals_by"] = []
    conditions = data.get("conditions")
    if (isinstance(conditions,list) and not re.search(
            r"[<>=%]|\b(zero|positive|negative|nonzero|above|below|over|under|than|least|most of|"
            r"at most|only|without|unsold|exceed\w*|no|0|with sales|that sold|having sales)\b", text)):
        measures = {metric for _,_,metric in levels.values() if metric}
        owners = registry.rankers()
        measures.update(owners[e][1].ranking.default_metric for e in levels)
        data["conditions"] = [c for c in conditions if not (
            isinstance(c,dict) and isinstance(c.get("metric"),str) and c["metric"] in measures and c.get("operator")=="gt"
            and c.get("value")==0 and not c.get("reference_metric"))]


def resolve_rank_question(message, data):
    """A metric question is redundant only if every ranked entity has a known measure."""
    question = data.get("clarification_question")
    if (not isinstance(question, str) or data.get("intent") not in ("analysis","report")
            or data.get("conditions") or data.get("operations") or data.get("totals_by")
            or re.search(r"\b(?:or|either|versus|compare|growth|decline|trend|margin|forecast)\b", message, re.I)
            or not re.search(r"\b(?:metric|measure|definition|define|measured|rank by|sales volume|profitability|gross profit)\b",
                             question, re.I)
            or re.search(r"\b(?:when|where|dates?|period|region|location|quantity|group|threshold|how many)\b",
                         question, re.I)):
        return
    from app.agents.registry import registry
    rankers = registry.rankers()
    levels, _ = ranking_levels(message, rankers)
    ranks = data.get("rankings")
    if (not levels or not isinstance(ranks,list) or len(ranks)!=len(levels)
            or not all(isinstance(r,dict) and isinstance(r.get("entity"),str) for r in ranks)
            or set(levels)!={r["entity"] for r in ranks}):
        return
    if all(metric in rankers[entity][1].ranking.metrics
           for entity, (_,_,metric) in levels.items()):
        data["clarification_question"] = None


def ground_filtered_rankings(message, data):
    """A filter restricts candidates without introducing a ranked parent."""
    ranks = data.get("rankings")
    if not isinstance(ranks, list) or not ranks or data.get("operations"):
        return
    if not all(isinstance(r, dict) and isinstance(r.get("entity"), str) for r in ranks):
        return
    from app.agents.registry import registry
    from app.schemas.ranking import explicit_groups
    rankers = registry.rankers()
    text = message + " " + str(data.get("objective", ""))
    requested, _ = ranking_levels(text, rankers)
    extras = data.get("filters")
    named = {f["name"]: f.get("values") for f in extras
             if isinstance(f, dict) and isinstance(f.get("name"), str)} if isinstance(extras, list) else {}
    for entity, (_, capability) in rankers.items():
        field = capability.ranking.filter_field
        values = data.get(field, named.get(field)) if field else None
        if not values or entity in requested or any(r["entity"] == entity for r in ranks):
            continue
        grouped = explicit_groups(text, [entity])
        single = isinstance(values, str) or (isinstance(values, list) and len(values) == 1)
        for rank in ranks:
            if rank.get("within") == entity:
                rank["within"] = None
            if single and not grouped and rank.get("per") == entity:
                rank["per"] = None


def ground_nested_selection(message, data):
    """Compile an explicit chain of pooled rankings before validating redundant step IDs."""
    if (not isinstance(data, dict) or data.get("intent") not in ("report","analysis","recommendation")
            or data.get("clarification_question") or data.get("conditions")
            or re.search(r"\b(each|every|per|separately|independently|grouped|breakdown|respectively)\b",
                         message, re.I)):
        return
    ranks = data.get("rankings")
    if not isinstance(ranks,list) or len(ranks)<2 or not all(isinstance(r,dict) for r in ranks):
        return
    from app.agents.registry import registry
    levels, parents = ranking_levels(message, registry.rankers())
    if (len(levels)!=len(ranks) or len(parents)!=len(ranks)-1
            or not all(isinstance(r.get("entity"),str) for r in ranks)
            or {r["entity"] for r in ranks} != set(levels)):
        return
    steps = data.get("operations", [])
    if not isinstance(steps,list) or (steps and (len(steps)!=len(ranks) or not all(
        isinstance(s,dict) and s.get("kind")=="rank" and s.get("source")==i
        for i,s in enumerate(steps)))):
        return
    # Only discard partitions that duplicate the selected parent or a fixed scope.
    fixed = {"region"} if data.get("region") else set()
    if any(r.get("per") not in (None, parents.get(r["entity"]), *fixed) for r in ranks):
        return
    for step in steps:
        groups = step.get("groups")
        if not isinstance(groups,list) or any(g not in (*parents.values(),*fixed) for g in groups):
            return
    for rank in ranks:
        entity = rank["entity"]
        direction, count, metric = levels[entity]
        rank.update(within=parents.get(entity), per=None, direction=direction)
        if count is not None:
            rank["limit"] = count
        if metric:
            rank["metric"] = metric
    data.update(operations=[], population="subset", requires_dependency_planning=True, workflow_hint=None)


def ranked(request):
    return request.ranking_for("product") is not None


def normalize_rankings(request, message):
    """Preserve structured model choices. Recover explicit counts and directions in sales phrases."""
    from app.schemas.ranking import Ranking, explicit_groups
    from app.agents.registry import registry

    specs = {spec.entity: spec for spec in request.rankings}
    rankers = registry.rankers()
    levels, parents = ranking_levels(message, rankers)
    if not levels:
        levels, parents = ranking_levels(request.objective, rankers)
    for entity, (direction, count, metric) in levels.items():
        old = specs.get(entity)
        contract = rankers[entity][1].ranking
        if metric not in contract.metrics:
            metric = old.metric if old else contract.default_metric
        if not metric:
            continue
        limit = count if count is not None else old.limit if old else 5
        if count is None and re.search(rf"\b(?:their|its)\s+(?:best|highest|worst|lowest)[ -]selling\s+{re.escape(entity)}s\b", message, re.I):
            limit = 1
        parent = parents.get(entity, old.within if old else None)
        maximum = rankers[entity][1].ranking.maximum
        if not 1 <= limit <= maximum:
            request.clarification_question = f"How many {entity} results should I rank (1 to {maximum})?"
            return
        specs[entity] = Ranking(entity=entity, metric=metric, direction=direction, limit=limit, within=parent, per=old.per if old else None)
    for entity in sorted(specs, key=lambda e: len(rankers[e][1].ranking.groups)):
        spec = specs[entity]
        groups = explicit_groups(message, rankers[entity][1].ranking.groups)
        # An outer partition is inherited through the immediate ranked parent.
        contract = rankers[entity][1].ranking
        parents_in_scope = [p for p in specs.values() if p.entity in contract.groups and p.per
                            and (p.per in groups or p.entity in groups)]
        if len(parents_in_scope) == 1:
            parent = parents_in_scope[0]
            if (spec.within == parent.entity or spec.per == parent.entity or parent.entity in groups
                    or re.search(rf"\b(?:their|its)\s+(?:\w+[- ]){{0,4}}{re.escape(entity)}s?\b", message, re.I)):
                groups = {parent.entity}
        if len(groups) > 1:
            request.clarification_question = f"Which grouping should I use for {entity}: {sorted(groups)}?"
            return
        if not groups and spec.within and specs.get(spec.within) and specs[spec.within].per:
            groups = {spec.within}
        group = next(iter(groups), spec.per)
        if group:
            if spec.within and spec.within != group:
                request.clarification_question = f"Should I group by {group} or rank within {spec.within}?"
                return
            specs[entity] = spec = spec.model_copy(update={"per": group, "within": group if group in specs else None})
        seen = {entity}
        while spec.within:
            if spec.within in seen or spec.within not in specs:
                request.clarification_question = "Which ranking should filter the other results?"
                return
            seen.add(spec.within)
            spec = specs[spec.within]
    if re.search(r"\bby sales\b", message, re.I) and not re.search(r"profit|revenue|value", message, re.I):
        for entity, spec in specs.items():
            if rankers[entity][1].ranking.default_metric == "units_sold":
                specs[entity] = spec.model_copy(update={"metric": "units_sold"})
    request.rankings = list(specs.values())


def stock_check(request):
    text = request.objective.lower()
    if not ranked(request):
        return False
    if "inventory" in request.departments and re.search(r"\b(?:stock|inventory) (?:of|for) (?:the |our )?(?:\w+ ){0,2}(?:top|highest|best|lowest|worst)\b", text):
        return True
    if request.ranking_for("product").per and "inventory" in request.departments and re.search(r"stock|inventory|reorder|replenish", text):
        return True
    return bool(re.search(
        rf"(?:stock|inventory|overstock\w*)(?: levels?)? (?:of|for|on|among|in) (?:the |our )?(?:{WORDS})\b"
        rf"|(?:{WORDS})\b.*(?:their|with|show|check|has|have|is|are|\bits\b).*(?:stock|inventory)"
        rf"|(?:{WORDS})\b.*(?:product|seller)s? (?:stock|inventory|overstocked|in excess)", text))


