from functools import partial

from app.agents.retail_selection import refine
from app.agents.base import Agent, Capability
from app.schemas.research import Query, Table
from app.tools.inventory_tools import history, purchases, stock, suppliers

from app.schemas.conditions import Measure
from app.schemas.ranking import RankingContract

MEASURES = {
    "current_stock": Measure(key="stock", unit="units", aliases=("stock", "stock level")),
    "reorder_level": Measure(key="reorder_level", unit="units"),
    "safety_stock": Measure(key="safety_stock", unit="units"),
    "max_stock_level": Measure(key="maximum", unit="units"),
}

PATTERNS = {
    "get_stock_levels": r"stock levels|current stock|current inventory|inventory levels|(?:stock|inventory) (?:of|for) (?:the )?(?:top|best)",
    "get_low_stock_products": r"low.stock|low on stock|below.*reorder",
    "get_overstocked_products": r"overstock|excess inventory",
    "get_supplier_details": r"supplier|lead time",
    "get_purchase_orders": r"purchase orders|procurement history",
    "get_incoming_stock": r"incoming|pending|in transit|outstanding|awaiting delivery",
    "get_stock_history": r"stock history|inventory history|movement",
}
TOOLS = {
    "get_stock_levels": ("Current stock, reorder, safety and maximum thresholds including products with normal stock", stock),
    "get_low_stock_products": ("Stock at or below reorder level", partial(stock, level="low")),
    "get_overstocked_products": ("Filter to products above maximum stock. Excludes products with normal stock", partial(stock, level="excess")),
    "get_supplier_details": ("Primary suppliers and lead times", suppliers),
    "get_purchase_orders": ("Procurement history by order date", purchases),
    "get_incoming_stock": ("Outstanding orders, in transit or pending delivery", partial(purchases, incoming=True)),
    "get_stock_history": ("Historical inventory movements", history),
}
EVIDENCE = {
    "get_stock_levels": ("replenishment", "stock_check"),
    "get_incoming_stock": ("replenishment",),
    "get_supplier_details": ("replenishment", "supplier_lookup"),
}
LEAD_RANK = RankingContract(entity="supplier", filter_field="supplier", identity="supplier", metrics={"lead_time_days": "lead_days"},
                            maximum=500, default_metric="lead_time_days")
inventory_agent = Agent(refine_selection=refine, name="inventory_agent", department="inventory",
                        description="physical stock, stock movements, suppliers and purchase orders",
                        capabilities=tuple(Capability(name=name, pattern=PATTERNS[name], description=label, input_schema=Query,
                                                      measures=MEASURES if name == "get_stock_levels" else {},
                                                      ranking=LEAD_RANK if name == "get_supplier_details" else None,
                                                      required_for=EVIDENCE.get(name, ()),
                                                      inputs={"products": "product_id"}, outputs={"product_ids": "product_id"},
                                                      filters=("products", "categories", "supplier"), output_schema=Table, handler=handler)
                                           for name, (label, handler) in TOOLS.items()))

