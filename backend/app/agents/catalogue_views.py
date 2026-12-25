"""Catalogue browsing uses the current product master, independent of sales history."""
import re

from app.schemas.research import Row

VIEWS = {"catalogue_categories", "catalogue_products"}
NOUN = r"(?:product categories|categories|products|items|catalogue|catalog)"
BROWSE = re.compile(
    rf"(?:(?:can|could) you )?(?:what(?: are)?|which|show(?: me)?|list|display|give me|find)"
    rf" (?:(?:all|the|our|different|available|a list of) )*"
    rf"(?P<subjects>{NOUN}(?: (?:and|with|&|and their) {NOUN}| by category)?)"
    r"(?: (?:that )?(?:do )?(?:we|you) (?:have|sell|offer|carry)| in (?:our |the )?catalog(?:ue)?)?"
)


def browse(message):
    text = " ".join(message.casefold().strip(" .?!").split()).removeprefix("please ")
    match = BROWSE.fullmatch(text)
    if not match:
        return None
    from app.schemas.business_request import BusinessRequest
    categories = match["subjects"] in {"categories", "product categories"}
    view = "catalogue_categories" if categories else "catalogue_products"
    return BusinessRequest(intent="report", objective=message, departments=["sales"], metrics=[view],
                           products=[], categories=[], start_date=None, end_date=None,
                           clarification_question=None, population="independent")


def catalogue_view(request):
    if (request.intent == "report" and request.departments == ["sales"] and request.metrics
            and set(request.metrics) <= VIEWS and not (request.rankings or request.operations
            or request.conditions or request.region or request.customer or request.start_date
            or request.monthly or request.filters or request.totals_by)):
        return "products" if "catalogue_products" in request.metrics else "categories"


def project(table, view):
    if view == "categories":
        rows = tuple(Row(category=name) for name in sorted({r.category for r in table.rows if r.category}))
    else:
        rows = tuple(Row(category=r.category, product=r.product, brand=r.brand)
                     for r in sorted(table.rows, key=lambda r: (r.category or "", r.product or "")))
    return table.model_copy(update={"rows": rows, "scope": "Current product catalogue"})
