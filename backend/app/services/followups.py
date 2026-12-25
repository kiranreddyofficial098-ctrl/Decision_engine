"""Resolve a single unambiguous edit to a previous read. Other turns use chat history."""
import re

from app.agents.ranking import ranking_levels
from app.agents.registry import registry
from app.schemas.business_request import BusinessRequest
from app.services.request_contract import MONTH_NAME, resolve_month


REGIONS = {"north":"North", "northern":"North", "south":"South", "southern":"South",
           "east":"East", "eastern":"East", "west":"West", "western":"West"}
STOCK = re.compile(
    r"(?:(?:check|show|display|get|list)(?: me)? |what about |how about )?(?:(?:their|its|the) )?(?:current )?"
    r"(?:inventory|stock)(?: levels?)?(?: (?:for|of) (?:them|it|these|those|these products|those products))?")
SUPPLIER = re.compile(
    r"(?:who (?:supplies|provides) (?:them|it|these|those|these products|those products)|"
    r"(?:(?:show|identify|find|list)(?: me)? |who (?:is|are) )?(?:(?:their|its|the) )?suppliers?)")
ADVICE = re.compile(
    r"(?:which(?: of (?:them|these|those))?(?: products?| ones?)? should (?:i|we) |"
    r"should (?:i|we) |do (?:i|we) need to )(?:reorder|replenish|restock)(?: (?:them|it|these|those))?")


def _question(message, question):
    return BusinessRequest(intent="analysis", objective=message, departments=["inventory"],
                           metrics=[], products=[], categories=[], start_date=None, end_date=None,
                           clarification_question=question)


def _selection(request):
    """Render the selection from fields so replaced dates and old actions don't persist."""
    labels = []
    for rank in request.rankings:
        metric = "sales volume" if rank.metric=="units_sold" else rank.metric.replace("_"," ")
        entity = rank.entity if rank.limit==1 else {"category":"categories"}.get(rank.entity,rank.entity+"s")
        label = f"{'bottom' if rank.ascending else 'top'} {rank.limit} {entity} by {metric}"
        if rank.per:
            label += f" per {rank.per}"
        if rank.within:
            label += f" within selected {rank.within}"
        labels.append(label)
    for key in ("products","categories"):
        if values := getattr(request,key):
            labels.append(", ".join(values))
    for key in ("region","supplier","customer"):
        if value := getattr(request,key):
            labels.append(f"{key} {value}")
    if request.start_date:
        labels.append(f"{request.start_date} to {request.end_date}")
    return " · ".join(labels)


def resolve_followup(message, previous):
    text = " ".join(message.casefold().strip(" .?!").split())
    text = re.sub(r"^(?:(?:please|now|next|then|actually|and|also),? )+", "", text)
    stock = STOCK.fullmatch(text)
    supplier = SUPPLIER.fullmatch(text)
    advice = ADVICE.fullmatch(text)
    has_selection = previous and (previous.products or previous.ranking_for("product")
                                  or (previous.categories and not previous.rankings))
    # Standalone report commands already have a natural catalogue-wide scope.
    # A bare topic or a dangling pronoun needs a selection instead.
    if (not has_selection and (stock or supplier)
            and re.match(r"^(?:check|show|display|get|list|find|identify)\b",text)
            and not re.search(r"\b(?:their|its|them|it|these|those)\b",text)):
        return None
    if previous and (previous.intent=="write" or previous.write_action or previous.order_quantity is not None):
        return None
    if previous and (previous.conditions or previous.operations or previous.filters):
        return None
    if previous and previous.monthly:
        # A single calendar-month rank is still one selection. Keep genuine
        # time series and trends on the conversational interpretation path.
        if (not previous.rankings or not previous.start_date or not previous.end_date
                or previous.start_date[:7] != previous.end_date[:7]
                or re.search(r"\b(monthly|trend|growth|each month|per month)\b",previous.objective,re.I)):
            return None
        previous = previous.model_copy(update={"monthly":False})
    if previous and previous.clarification_question:
        return None
    if stock or supplier or advice:
        if not has_selection:
            topic = "inventory" if stock else "supplier details" if supplier else "reorder advice"
            return _question(message, f"Which products or category should I check for {topic}? You can also say all products.")
        if not previous.rankings and (previous.region or previous.customer):
            return None
        data = previous.model_dump()
        selection = _selection(previous)
        action, metric = ("identify their suppliers","supplier") if supplier else ("check their inventory","current_stock")
        if advice:
            action, metric = "recommend which products to reorder","reorder_quantity"
        dependent = bool(previous.rankings)
        data.update(intent="recommendation" if advice else "report", metrics=[metric],
                    departments=["sales","inventory"] if dependent or advice else ["inventory"],
                    objective=f"Select {selection} and {action}", workflow_hint=None,
                    population="subset" if dependent else "independent",requires_dependency_planning=dependent)
        return BusinessRequest.model_validate(data)
    if not previous or not previous.rankings:
        return None

    data = previous.model_dump()
    scope = re.sub(r"^(?:(?:restrict|limit|change|switch|filter)(?: that| it| them| those)? to |use |only |for |in )", "", text)
    scope = re.sub(r"^(?:the )| (?:instead|only)$", "", scope)
    area = re.sub(r" (?:region|india)$", "", scope)
    if area in REGIONS:
        if previous.ranking_for("region") or any(r.per=="region" for r in previous.rankings):
            return None
        data["region"] = REGIONS[area]
    elif MONTH_NAME.fullmatch(scope):
        resolve_month(scope, data)
    else:
        # Only accept a single complete ranking phrase referring to one selected parent.
        child = re.fullmatch(r"(?:(?:find|show|list|get|identify)(?: me)? )?(its|their) (.+)",text)
        if not child or len(previous.rankings)!=1:
            return None
        rankers = registry.rankers()
        spans = []
        levels, _ = ranking_levels(child[2], rankers, spans=spans)
        if len(levels)!=1 or spans != [(0,len(child[2]))]:
            return None
        entity, (direction, count, metric) = next(iter(levels.items()))
        parent = previous.rankings[0]
        owner, cap = rankers[entity]
        if (not count or not metric or metric not in cap.ranking.metrics or count>cap.ranking.maximum
                or parent.entity not in cap.ranking.groups or parent.entity==entity):
            return None
        if parent.limit>1:
            return _question(message, f"Should I rank across the selected groups or within each {parent.entity}?")
        data["rankings"].append(dict(entity=entity,direction=direction,limit=count,metric=metric,
                                     within=parent.entity,per=parent.entity if parent.per else None))
        data.update(intent="report",metrics=[metric],workflow_hint=None,population="subset",
                    departments=list(dict.fromkeys([*previous.departments,owner])),
                    requires_dependency_planning=True)
    updated = BusinessRequest.model_validate(data)
    updated.objective = "Select " + _selection(updated)
    if previous.ranking_for("product") and "inventory" in previous.departments:
        updated.objective += " and " + ("recommend what to reorder" if updated.intent=="recommendation"
                                       else "identify their suppliers" if "supplier" in updated.metrics
                                       else "check their inventory")
    return updated
