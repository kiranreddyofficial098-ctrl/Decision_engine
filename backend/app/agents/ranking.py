"""Shared interpretation of product ranking and stock checks."""
import re

RANK = "get_top_selling_products"  # Keep the existing registered capability ID.
WORDS = r"top|best|highest|most|lowest|bottom|worst|least|fewest"
LOW = r"\b(?:lowest|bottom|worst|least|fewest)\b"


NUMBERS = "one two three four five six seven eight nine ten".split()

def ranking_levels(text, rankers):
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
    levels, parents = {}, {}
    for i, match in enumerate(matches):
        entity, count = nouns[match["target"]]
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


