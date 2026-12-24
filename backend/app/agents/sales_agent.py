from functools import partial

from app.agents.retail_selection import refine
from app.agents.base import Agent, Capability
from app.schemas.research import Query, Table
from app.tools.product_tools import details
from app.tools.sales_tools import RANKINGS, sales

from app.schemas.conditions import Measure

MEASURES = {
    "sales_growth": Measure(key="units_change_pct", unit="percent", method="trend"),
    "gross_margin": Measure(key="gross_margin_pct", unit="percent", method="margin",
                            aliases=("gross profit margin", "profit margin")),
    "units_sold": Measure(key="units", unit="units"),
    "revenue": Measure(key="revenue_inr", unit="INR"),
}

PATTERNS = {
    "get_brand_sales": r"by brand|brand comparison",
    "get_top_selling_products": r"\b(?:top|best)[ -](?:\w+[ -])?(?:sell(?:ing|ers)|products?|items?|by revenue)\b",
    "get_sales_history": r"trend|declin|rising|increasing demand|sales history|units sold|monthly sales|sales by product",
    "get_revenue": r"revenue|profit|total sales",
    "get_category_sales": r"categor(y|ies)",
    "get_regional_sales": r"region",
    "get_customer_orders": r"customer|order history|cus\d+",
    "get_product_details": r"catalog|product details|unit price|selling price",
}
TOOLS = {
    "get_brand_sales": ("Group delivered sales, revenue and gross profit by brand", partial(sales, group="brand")),
    "get_top_selling_products": ("Rank products by units, revenue or gross profit. Returns product IDs, names, categories, units, revenue, cost and profit.", partial(sales, group="top")),
    "get_sales_history": ("Product sales and trends", partial(sales, group="product")),
    "get_revenue": ("Combined sales, revenue, gross cost and profit, optionally grouped by month", partial(sales, group="total")),
    "get_category_sales": ("Group delivered sales by category or select leading categories. A category filter alone does not require this tool.", partial(sales, group="category")),
    "get_regional_sales": ("Group delivered sales by customer region. A regional filter alone does not require this tool.", partial(sales, group="region")),
    "get_customer_orders": ("Delivered orders and customer purchase history", partial(sales, group="customer")),
    "get_product_details": ("Catalogue attributes, current price and unit cost. Only select for explicit catalogue or pricing questions.", details),
}
RANK_TOOLS = {"get_top_selling_products": "product", "get_category_sales": "category",
              "get_regional_sales": "region"}
EXPORTS = {
    "get_category_sales": {"category_names": "category"},
    "get_regional_sales": {"region_names": "region"},
    **{name: {"product_ids": "product_id"} for name in
       ("get_top_selling_products", "get_sales_history", "get_product_details")},
}
sales_agent = Agent(refine_selection=refine, name="sales_agent", department="sales",
                    description="customers, sales, revenue, profit, catalogue and order history",
                    capabilities=tuple(Capability(name=name, pattern=PATTERNS[name], description=label, input_schema=Query,
                                                  measures=MEASURES if name == "get_sales_history" else {},
                                                  required_for=("demand_history",) if name == "get_sales_history" else (),
                                                  requires_ranking=name == "get_top_selling_products",
                                                  ranking=RANKINGS.get(RANK_TOOLS.get(name)),
                                                  inputs={"products": "product_id",
                                                          **({"regions": "region"} if name in {"get_category_sales", "get_top_selling_products"} else {}),
                                                          **({"categories": "category"} if name == "get_top_selling_products" else {})},
                                                  outputs=EXPORTS.get(name, {}),
                                                  filters=("products", "categories", "supplier", "region", "customer"),
                                                  output_schema=Table, handler=handler)
                                       for name, (label, handler) in TOOLS.items()))

