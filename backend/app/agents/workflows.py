"""Read-only workflow definitions. Model hints never override eligibility or permissions."""
from dataclasses import dataclass
import re
from typing import Callable

from app.agents.ranking import RANK, ranked
from app.schemas.execution_plan import InputMapping

CATEGORY = "get_category_sales"
HISTORY = "get_sales_history"
STOCK = "get_stock_levels"
SUPPLY = (STOCK, "get_supplier_details", "get_incoming_stock")
SUPPLY_PATTERN = r"\b(?:replenish\w*|restock\w*|reorder(?! level)\w*|stockouts?|run out|inventory risk)\b"
EXCESS = "get_overstocked_products"
LOW = "get_low_stock_products"
SUPPLIER = "get_supplier_details"
TOTAL = "get_revenue"

SALES_METRICS = frozenset("sales units units_sold sales_units quantity_sold revenue sales_revenue "
                          "total_revenue gross_profit profit cost gross_cost".split())
STOCK_METRICS = frozenset("inventory stock current_stock stock_levels inventory_levels reorder_level "
                          "max_stock_level safety_stock stock_level".split())
SUPPLY_METRICS = STOCK_METRICS | frozenset("units_sold sales lead_time_days incoming_stock replenishment "
                                          "stockout_risk reorder_quantity demand lead_time".split())
PERFORMANCE = SALES_METRICS | frozenset("growth sales_growth sales_trend sales_trends monthly_sales "
                                      "profit_margin gross_margin margin sales_decline".split())


def needs_supply(request):
    return request.intent in {"analysis", "recommendation"} and bool(
        re.search(SUPPLY_PATTERN, request.objective, re.I)
        or set(request.metrics) & {"replenishment", "reorder_quantity", "stockout_risk"})


def mentions(request, pattern):
    return bool(re.search(pattern, request.objective, re.I))


@dataclass(frozen=True)
class Route:
    name: str
    description: str
    intents: tuple[str, ...]
    metrics: frozenset[str]
    eligible: Callable
    sales: tuple[str, ...] = ()
    inventory: tuple[str, ...] = ()
    edges: tuple[tuple[str, str, str, str], ...] = ()
    methods: tuple[str, ...] = ()
    monthly: bool = False
    ranking: bool = False

    def select(self, agents):
        wanted = {k: v for k, v in (("sales", self.sales), ("inventory", self.inventory)) if v}
        if sorted(a.department for a in agents) != sorted(wanted):
            return None
        selections = []
        for agent in agents:
            allowed = {c.name: c for c in agent.capabilities if c.permission == "read" and c.handler}
            if not set(wanted[agent.department]) <= allowed.keys():
                return None
            selections.append([(allowed[name], self.name) for name in wanted[agent.department]])
        return selections

    def bind(self, tasks):
        ids = {task.capability: task for task in tasks}
        for source, export, target, field in self.edges:
            dest = ids[target]
            origin = ids[source].task_id
            dest.depends_on.append(origin)
            dest.input_mapping[field] = InputMapping(source_task=origin, source_field=export)

    def covers(self, req):
        if req.intent not in self.intents or not self.eligible(req):
            return False
        if req.requires_dependency_planning and not self.edges:
            return False
        if not self.ranking and req.rankings:
            return False
        if not self.sales and (req.customer or req.region or req.monthly):
            return False
        if not self.sales and (req.start_date or req.end_date) and mentions(req, r"\bhistor|as of|last month|previous"):
            return False
        return all(metric.lower().replace(" ", "_") in self.metrics for metric in req.metrics)


REGISTRY = (
    Route("replenishment", "Inventory replenishment from sales, stock, incoming deliveries and lead times",
          ("analysis", "recommendation"), SUPPLY_METRICS, needs_supply,
          sales=(HISTORY,), inventory=SUPPLY, methods=("replenishment",)),
    Route("category_ranking", "Replenishment for ranked products across ranked categories",
          ("recommendation",), SUPPLY_METRICS,
          lambda r: needs_supply(r) and len(r.rankings) == 2 and r.ranking_for("product")
          and r.ranking_for("product").within == "category",
          sales=(CATEGORY, RANK), inventory=SUPPLY, ranking=True, methods=("replenishment",),
          edges=((CATEGORY, "category_names", RANK, "categories"),
                 *((RANK, "product_ids", tool, "products") for tool in SUPPLY))),
    Route("monthly_sales", "Monthly delivered sales totals, including revenue and gross profit",
          ("report",), SALES_METRICS | {"monthly_sales"},
          lambda r: (r.monthly or mentions(r, r"monthly|month.by.month")) and
          mentions(r, r"sales|revenue|profit|units sold") and not mentions(r, r"by product|each product|per product"),
          sales=(TOTAL,), monthly=True),
    Route("low_stock", "Products at or below reorder level", ("report", "analysis"),
          STOCK_METRICS | {"low_stock", "low_stock_products"},
          lambda r: mentions(r, r"low.stock|low on stock|below.*reorder|at.*reorder level"),
          inventory=(LOW,)),
    Route("supplier_lookup", "Primary suppliers and lead times by product", ("report",),
          frozenset("supplier supplier_id supplier_name supplier_details suppliers lead_days lead_time lead_time_days".split()),
          lambda r: mentions(r, r"supplier|lead time"), inventory=(SUPPLIER,)),
    Route("inventory_summary", "Current stock and stock thresholds", ("report", "analysis"),
          STOCK_METRICS, lambda r: mentions(r, r"inventory summary|summari[sz]e.*inventory|current inventory|stock levels|current stock"),
          inventory=(STOCK,)),
    Route("sales_performance", "Product sales trends, unit growth and profitability",
          ("analysis",), PERFORMANCE,
          lambda r: mentions(r, r"performance|growth|declin|trend|margin|profitability") and
          not mentions(r, r"compare|versus|\bvs\b|overall|company.wide|total sales"),
          sales=(HISTORY,), monthly=True),
    Route("excess_inventory", "Overstocked products and their sales performance",
          ("analysis", "recommendation"), PERFORMANCE | STOCK_METRICS | {"excess_stock", "excess_inventory", "overstock"},
          lambda r: mentions(r, r"overstock|excess (?:inventory|stock)") and not needs_supply(r),
          sales=(HISTORY,), inventory=(EXCESS,), edges=((EXCESS, "product_ids", HISTORY, "products"),)),
    Route("product_comparison", "Compare named products on sales, gross margin and stock",
          ("analysis",), PERFORMANCE | STOCK_METRICS,
          lambda r: len(set(map(str.casefold, r.products))) >= 2 and mentions(r, r"compar|versus|\bvs\b")
          and not needs_supply(r), sales=(HISTORY,), inventory=(STOCK,), methods=("margin", "compare_products")),
)


def descriptions():
    return "\n".join(f"{route.name} - {route.description}" for route in REGISTRY)


def match_route(request, agents):
    """Select only complete matches. Unknown or ambiguous scopes stay dynamic."""
    if (request.clarification_question or request.intent not in {"report", "analysis", "recommendation"}
            or request.write_action or request.order_quantity is not None):
        return None, None
    if mentions(request, r"\b(?:also|independently|separately|forecast|projection|breakdown|plus|"
                         r"by region|by category|customer orders|movement|purchase history)\b|;"):
        return None, None
    if set(request.departments) != {a.department for a in agents}:
        return None, None
    candidates = [route for route in REGISTRY if route.covers(request)]
    if len(candidates) != 1:
        return None, None
    route, = candidates
    if request.workflow_hint and request.workflow_hint != route.name:
        return None, None
    # Reject extra operations. Filters and metrics already returned by a selected
    # tool need no additional grouping or summary reads.
    covered = set(route.sales + route.inventory)
    if HISTORY in covered or RANK in covered:
        covered.add(TOTAL)
    if TOTAL in covered:
        covered.add(HISTORY)
    if request.categories:
        covered.add(CATEGORY)
    if request.region:
        covered.add("get_regional_sales")
    if request.customer:
        covered.add("get_customer_orders")
    if request.supplier:
        covered.add(SUPPLIER)
    if LOW in covered or EXCESS in covered:
        covered.add(STOCK)
    for agent in agents:
        for cap in agent.capabilities:
            if cap.pattern and cap.name not in covered and mentions(request, cap.pattern):
                return None, None
    selected = route.select(agents)
    return (route, selected) if selected else (None, None)
