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
        rf"\b(?P<order>{WORDS})[ -]+(?:(?P<count>\d+|{'|'.join(NUMBERS)})[ -]+)?"
        r"(?:(?:best|worst|selling|performing|profitable|revenue|profit)[ -]+)*"
        rf"(?P<target>{'|'.join(map(re.escape, nouns))})\b")
    text = text.lower()
    matches = list(pattern.finditer(text))
    levels, parents = {}, {}
    for i, match in enumerate(matches):
        entity, count = nouns[match["target"]]
        word = match["count"]
        if word:
            count = int(word) if word.isdigit() else NUMBERS.index(word) + 1
        direction = "ascending" if re.fullmatch(LOW, match["order"]) else "descending"
        end = matches[i+1].start() if i+1 < len(matches) else len(text)
        gap = text[match.end():end]
        metric = re.match(r"\s+(?:by|based on) (?:gross )?(profit|revenue|units sold)\b", gap)
        metric = metric[1].replace(" ", "_") if metric else next(
            (m for m in ("profit", "revenue") if m in match[0]), None)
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
    from app.schemas.ranking import Ranking
    from app.agents.registry import registry

    specs = {spec.entity: spec for spec in request.rankings}
    rankers = registry.rankers()
    levels, parents = ranking_levels(message, rankers)
    if not levels:
        levels, parents = ranking_levels(request.objective, rankers)
    for entity, (direction, count, metric) in levels.items():
        old = specs.get(entity)
        supported = rankers[entity][1].ranking.metrics
        if metric not in supported:
            metric = old.metric if old else "units_sold" if "units_sold" in supported else None
        if not metric:
            continue
        limit = count if count is not None else old.limit if old else 5
        parent = parents.get(entity, old.within if old else None)
        maximum = rankers[entity][1].ranking.maximum
        if not 1 <= limit <= maximum:
            request.clarification_question = f"How many {entity} results should I rank (1 to {maximum})?"
            return
        specs[entity] = Ranking(entity=entity, metric=metric, direction=direction, limit=limit, within=parent)
    for entity, spec in specs.items():
        seen = {entity}
        while spec.within:
            if spec.within in seen or spec.within not in specs:
                request.clarification_question = "Which ranking should filter the other results?"
                return
            seen.add(spec.within)
            spec = specs[spec.within]
    request.rankings = list(specs.values())


def stock_check(request):
    text = request.objective.lower()
    if not ranked(request):
        return False
    return bool(re.search(
        rf"(?:stock|inventory|overstock\w*)(?: levels?)? (?:of|for|on|among|in) (?:the |our )?(?:{WORDS})\b"
        rf"|(?:{WORDS})\b.*(?:their|with|show|check|has|have|is|are|\bits\b).*(?:stock|inventory)"
        rf"|(?:{WORDS})\b.*(?:product|seller)s? (?:stock|inventory|overstocked|in excess)", text))


