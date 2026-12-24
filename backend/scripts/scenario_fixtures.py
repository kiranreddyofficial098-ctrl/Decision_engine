"""Fixed interpretations for the offline chat suite. No tool outputs or answers."""
import json
from pathlib import Path

CASES = Path(__file__).with_name("scenarios.txt").read_text(encoding="utf8").splitlines()
SALES, INV, BOTH = "sales", "inventory", "sales inventory"


def rank(entity="product", metric="units_sold", n=1, *, low=False, within=None, per=None):
    return dict(entity=entity, metric=metric, direction="ascending" if low else "descending",
                limit=n, within=within, per=per)


def fixture(key, departments=SALES, *ranks, intent="report", metrics="", dates=None, **options):
    case, turn = map(int, key.split("."))
    text = CASES[case-1].split("|")[turn-1]
    data = dict(intent=intent, objective=text, departments=departments.split(), metrics=metrics.split(),
                products=[], categories=[], rankings=list(ranks), start_date=None, end_date=None,
                clarification_question=None)
    if dates:
        data.update(start_date="2026-"+dates[0], end_date="2026-"+dates[1])
    data.update(options)
    return data


def fixtures():
    oct_period = ("10-01","10-31")
    r = rank
    rev = r(metric="revenue", n=3)
    bottom = r("category", low=True)
    sub = r(metric="profit", n=2, within="category")
    cases = {}
    def add(key,*args,**options):
        key = str(key) if "." in str(key) else f"{key:02}.1"
        cases[key] = fixture(key,*args,**options)
    add(1, SALES, r(metric="selling_price",n=5))
    add(2, INV, r("supplier","lead_time_days"))
    add(3, INV, products=["Samsung"], conditions=[dict(metric="current_stock",operator="gt",value=0)])
    add(4, SALES, region="Maharashtra", dates=oct_period, metrics="customer_orders")
    add(5, INV, metrics="incoming_stock")
    add(6, SALES, metrics="gross_profit units_sold")
    add(7, SALES, r(metric="revenue",n=5),dates=("09-01","10-31"))
    add(8, SALES, r("region","revenue",low=True),categories=["Smartphones"])
    add(9, SALES, conditions=[dict(metric="gross_margin",operator="lt",value=15)])
    add(10, SALES, products=["Sony","JBL"], metrics="brand_sales", dates=("07-01","09-30"))
    add(11, BOTH, r(metric="profit",n=3), metrics="supplier gross_profit")
    add(12, BOTH, r(metric="revenue",low=True), metrics="excess_inventory revenue")
    add(13, BOTH, r(n=5), metrics="supplier units_sold")
    add(14, BOTH, metrics="units_sold current_stock safety_stock",
        conditions=[dict(metric="current_stock",operator="lt",reference_metric="safety_stock")])
    add(15, BOTH, r(metric="profit"), metrics="low_stock gross_profit", dates=oct_period)
    add(16, SALES, r("category","profit",2,per="region"), r(low=True,within="category",per="category"))
    add(17, BOTH, r("category",n=2,low=True), r(metric="revenue",within="category"), region="North", metrics="current_stock")
    add(18, BOTH, r(metric="profit",n=3,per="category"),metrics="supplier gross_profit")
    add(19, BOTH, r("category","profit",low=True,per="region"),r(within="category",per="category"),metrics="current_stock")
    add(20, BOTH, r("category",n=2,per="region"), r(metric="revenue",n=2,within="category",per="category"),
        intent="recommendation",metrics="reorder_quantity")
    for number in range(21,27):
        key = f"{number}.1"
        cases[key] = json.loads((Path(__file__).with_name("scenario_samples.json")).read_text(encoding="utf8"))[key]
    add(27,BOTH,intent="analysis",metrics="stockout_risk")
    add(28,BOTH,intent="recommendation",categories=["Smartphones"],metrics="replenishment")
    add(29,BOTH,intent="analysis",metrics="incoming_stock replenishment")
    add(30,BOTH,intent="recommendation",metrics="replenishment lead_time_days current_stock")
    add("31.1", SALES, rev)
    add("31.2", SALES, rev, region="West", objective="Top three products by revenue in the West region")
    add("31.3", BOTH, rev, region="West", objective="Top three products by revenue in West region and check their inventory")
    add("31.4", BOTH, rev, region="West", intent="recommendation",metrics="reorder_quantity",
        objective="Which of the top three products by revenue in West should I reorder?")
    add("32.1", SALES, bottom, dates=("09-01","09-30"))
    add("32.2", SALES, bottom, dates=oct_period, objective="Lowest selling category in October")
    add("32.3", SALES, bottom, sub, dates=oct_period, objective="Two most profitable products in the lowest selling category in October")
    add("32.4", BOTH, bottom, sub, dates=oct_period, metrics="supplier",
        objective="Find the suppliers of the two most profitable products in the lowest selling category in October")
    add("33.1", SALES, intent="analysis", clarification_question="Which performance metric?")
    add("33.2", SALES, intent="analysis", metrics="sales_growth", clarification_question="Which sales period?")
    for turn in (3,4):
        filters = [dict(metric="sales_growth",operator="lt",value=0)]
        if turn == 4:
            filters.append(dict(metric="current_stock",operator="gt",reference_metric="max_stock_level"))
        add(f"33.{turn}", SALES if turn==3 else BOTH, intent="analysis", metrics="sales_growth", dates=("08-01","11-30"),
            objective="Find products with declining sales over the last four months"+(" and excess inventory" if turn==4 else ""),
            conditions=filters)
    add("34.1", SALES, r(n=5), categories=["Smartphones"])
    add("34.2", INV, metrics="incoming_stock")
    add("34.3", INV, metrics="supplier incoming_stock", objective="Which suppliers are involved in pending purchase orders?")
    add("34.4", BOTH, r(n=5),categories=["Smartphones"],objective="Check stock of the five best selling smartphones")
    for turn, qty in enumerate((20,30,30),1):
        add(f"35.{turn}", INV, intent="write", products=["Dell Inspiron 15"],write_action="purchase_order",order_quantity=qty)
    return cases
