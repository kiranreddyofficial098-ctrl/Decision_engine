"""Retail-specific evidence requirements and keyword disambiguation."""
import re
from app.agents.catalogue_views import catalogue_view
from app.agents.ranking import stock_check
from app.agents.semantics import inventory_selector, needs_supply, supply_screen, extreme_dimension
from app.agents.workflows import CATEGORY, STOCK


def refine(agent, request, matches, required):
    text = request.objective.casefold()
    if supply_screen(request) and not request.rankings and not request.conditions:
        return sorted(required), required
    if agent.department == "inventory":
        if (request.intent == "report" and request.metrics == ["incoming_stock"]
                and not request.conditions and not request.rankings and not required
                and not re.search(r"lead time|supplier details|also|separately|history|\band\b", text)):
            return ["get_incoming_stock"], {"get_incoming_stock"}
        selector = inventory_selector(request)
        if selector:
            required.add(selector)
        if ("get_incoming_stock" in matches and not needs_supply(request)
                and not re.search(r"lead time|supplier details|also|separately", text)):
            matches = [m for m in matches if m != "get_supplier_details"]
            required.add("get_incoming_stock")
    if agent.department == "sales":
        if catalogue_view(request) and not required:
            return ["get_product_details"], {"get_product_details"}
        if required and request.intent == "report" and not request.rankings and extreme_dimension(text):
            return sorted(required), required
        if "brand_sales" in request.metrics or ("brand" in text and "compar" in text):
            required.add("get_brand_sales")
            matches = [m for m in matches if m not in ("get_sales_history", "get_revenue")]
        if request.ranking_for("product") and not re.search(r"\b(?:total|also|separately|independently|combined revenue)\b", text):
            matches = [m for m in matches if m != "get_revenue"]
        dimensions = {r.per for r in request.rankings if r.per}
        if request.rankings and re.search(r"\bacross all (?:the )?regions?\b", text):
            dimensions.add("region")
        redundant = {cap.name for cap in agent.capabilities if cap.ranking
                     and cap.ranking.entity in dimensions and not request.ranking_for(cap.ranking.entity)}
        matches = [name for name in matches if name not in redundant]
        if request.region and not re.search(r"by region|regional breakdown|across regions", text):
            matches = [m for m in matches if m != "get_regional_sales"]
        if request.categories and not re.search(r"by categor|category breakdown|across categor", text):
            matches = [m for m in matches if m != CATEGORY]
    if agent.department == "sales" and not matches and re.search(
            r"\bsales (?:of|for|from|among)\b|\bsales and (?:current )?(?:stock|inventory)", text):
        matches.append("get_sales_history")
    # A grouped report already includes sales, revenue, cost and gross profit.
    if "get_regional_sales" in matches or "get_category_sales" in matches:
        matches = [m for m in matches if m != "get_revenue"]
    if "get_incoming_stock" in matches and "get_purchase_orders" in matches and "history" not in text:
        matches.remove("get_purchase_orders")
    if any(c.ranking and c.name in required for c in agent.capabilities) and not re.search(r"\b(total|combined|also|independently|separately)\b", text):
        matches = [m for m in matches if m != "get_revenue"]
    if STOCK in required and stock_check(request) and not re.search(r"\b(also|independently|separately)\b", text):
        matches = [m for m in matches if m not in {"get_low_stock_products", "get_overstocked_products"}]
    return matches, required
