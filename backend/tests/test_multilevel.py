import os
import unittest
from collections import Counter, defaultdict
from unittest.mock import patch
from uuid import uuid4

from app.agents.planning_agent import propose
from app.agents.registry import registry
from app.orchestration.graph import initialize_workflow
from app.orchestration.orchestrator import orchestrate, resolve_inputs
from app.schemas.business_request import BusinessRequest
from app.schemas.research import FilterError
from app.services.llm_service import normalize_period

QUESTION = ("Find the top three selling categories in each region, identify their best-selling "
            "products and check whether those products have sufficient inventory.")


def screen(text=QUESTION):
    def rank(entity, per, limit, within=None):
        return dict(entity=entity, metric="units_sold", direction="descending", limit=limit, per=per, within=within)
    req = BusinessRequest(intent="analysis", objective=text, departments=["sales", "inventory"],
                          rankings=[rank("product", "category", 1, "category"), rank("category", "region", 3)],
                          metrics=["units_sold", "current_stock", "reorder_level"], products=[], categories=[],
                          start_date=None, end_date=None, clarification_question=None)
    return normalize_period(req, text)


class MultiLevel(unittest.IsolatedAsyncioTestCase):
    async def test_pooled_ranking_with_duplicate_operation_index(self):
        import json
        from app.services.request_contract import RequestParser
        text = ("Identify the highest-revenue product in the two worst-performing categories "
                "in North by sales and check its inventory.")
        data = screen().model_dump()
        data.update(intent="report",objective=text,region="North",workflow_hint="sales_performance",
                    population="independent",metrics=["revenue","current_stock"],rankings=[
                        dict(entity="category",metric="units_sold",direction="ascending",limit=2,per="region"),
                        dict(entity="product",metric="revenue",direction="descending",limit=1,
                             within="category",per="category")],
                    operations=[dict(kind="rank",source=0,index=1,groups=["region"]),
                                dict(kind="rank",source=1,index=1,groups=["category"])])
        req = normalize_period(RequestParser(text).parse(json.dumps(data)),text)
        self.assertIsNone(req.clarification_question)
        self.assertFalse(req.operations)
        self.assertEqual([(r.entity,r.metric,r.limit,r.direction,r.within,r.per) for r in req.rankings],
                         [("category","units_sold",2,"ascending",None,None),
                          ("product","revenue",1,"descending","category",None)])
        plan = await propose(req,registry.discover(req.departments))
        tasks = {t.capability:t for t in plan.tasks}
        product = tasks["get_top_selling_products"]
        self.assertEqual(product.parameters.region,"North")
        self.assertEqual(product.input_mapping["categories"].source_task,tasks["get_category_sales"].task_id)
        self.assertEqual(tasks["get_stock_levels"].input_mapping["products"].source_task,product.task_id)
        # An explicit per-parent request must not be collapsed into a pooled selection.
        grouped = text.replace("in the two","in each of the two")
        data.update(operations=[],objective=grouped)
        data["rankings"][0]["per"] = None
        req = normalize_period(RequestParser(grouped).parse(json.dumps(data)),grouped)
        self.assertEqual(req.ranking_for("product").per,"category")

    def test_advice_after_mixed_metric_rankings(self):
        import json
        from app.services.request_contract import RequestParser
        text = "Find the two highest-selling categories in each region, identify their top two products by revenue and recommend which ones need replenishment."
        data = screen().model_dump()
        data.update(objective=text, intent="recommendation", conditions=[
            dict(metric="current_stock", operator="lte", reference_metric="reorder_level")])
        data["rankings"][1]["metric"] = "revenue"
        raw = json.dumps(data)
        req = normalize_period(RequestParser(text).parse(raw), text)
        self.assertIsNone(req.clarification_question)
        self.assertEqual(req.intent, "recommendation")
        self.assertFalse(req.conditions)
        self.assertEqual({r.entity:(r.metric,r.limit,r.per,r.within) for r in req.rankings},
                         {"category":("units_sold",2,"region",None),
                          "product":("revenue",2,"category","category")})
        explicit = RequestParser(text + " Only include products below their reorder level.").parse(raw)
        self.assertTrue(explicit.conditions)
        self.assertFalse(explicit.clarification_question)
        self.assertEqual([(s.kind,s.source) for s in explicit.operations],
                         [("filter",0),("rank",1),("rank",2)])

    async def test_grouped_product_supplier_lookup(self):
        import json
        from app.services.request_contract import RequestParser
        text = "Find the top three products by gross profit in each category and identify their suppliers"
        product = dict(entity="product", metric="gross_profit", direction="descending", limit=3, per="category")
        supplier = dict(entity="supplier", metric="lead_time_days", direction="ascending", limit=1)
        for scope in ["within", "per"]:
            data = screen().model_dump()
            data.update(intent="report", objective=text, metrics=["profit"],
                        rankings=[product, {**supplier, scope:"product"}])
            req = normalize_period(RequestParser(text).parse(json.dumps(data)), text)
            self.assertIsNone(req.clarification_question)
            self.assertEqual([r.entity for r in req.rankings], ["product"])
            self.assertEqual(req.rankings[0].per, "category")
            plan = await propose(req, registry.discover(req.departments))
            tasks = {t.capability:t for t in plan.tasks}
            lookup = tasks["get_supplier_details"]
            self.assertIsNone(lookup.parameters.ranking)
            self.assertEqual(lookup.input_mapping["products"].source_task,
                             tasks["get_top_selling_products"].task_id)
        explicit = text + " and rank their suppliers by lead time"
        data.update(objective=explicit, rankings=[product, dict(supplier, within="product")])
        parsed = RequestParser(explicit).parse(json.dumps(data))
        self.assertTrue(parsed.ranking_for("supplier"))
        self.assertTrue(parsed.clarification_question)

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_profit_leaders_and_suppliers(self):
        import json
        from app.services.request_contract import RequestParser
        from app.database.connection import get_database
        text = "Find the three most profitable products and identify their suppliers."
        data = screen().model_dump()
        data.update(intent="report",objective=text,metrics=["profit"],rankings=[
            dict(entity="product",metric="profit",direction="descending",limit=3)])
        req = normalize_period(RequestParser(text).parse(json.dumps(data)),text)
        state = initialize_workflow(uuid4(),text,req)
        with patch("app.agents.selection.structured_model",side_effect=AssertionError), \
             patch("app.agents.dependencies.structured_model",side_effect=AssertionError), \
             patch("app.agents.insights.ask",side_effect=AssertionError):
            result = await orchestrate(state,lambda *a,**kw:None)
        self.assertEqual(result["status"],"completed",result["errors"])
        db = get_database()
        profit = Counter()
        for order in db.orders.find({"status":"Delivered"}):
            for item in order["items"]:
                profit[item["product_id"]] += item["quantity"] * (
                    item["unit_price"].to_decimal() - item["unit_cost"].to_decimal())
        top = sorted(profit,key=lambda pid:(-profit[pid],pid))[:3]
        suppliers = {s["_id"]:s["name"] for s in db.suppliers.find()}
        expected = {p["_id"]:suppliers[p["supplier_id"]] for p in db.products.find({"_id":{"$in":top}})}
        tables = list(result["task_results"].values())
        ranked, = [t["rows"] for t in tables if t.get("ranking",{}).get("entity")=="product"]
        self.assertEqual([r["product_id"] for r in ranked],top)
        self.assertEqual({r["product_id"]:r["supplier"] for t in tables for r in t.get("rows",[])
                          if r.get("supplier")},expected)

    async def test_paths(self):
        req = screen()
        self.assertFalse(req.clarification_question)
        with patch("app.agents.selection.structured_model", side_effect=AssertionError):
            tasks = (await propose(req, registry.discover(req.departments))).tasks
        caps = {t.task_id: registry.resolve(t.agent, t.capability) for t in tasks}
        parent, child, stock = [next(t for t in tasks if t.capability == name) for name in
                                ("get_category_sales", "get_top_selling_products", "get_stock_levels")]
        self.assertEqual(child.depends_on, [parent.task_id])
        self.assertEqual(stock.depends_on, [child.task_id])
        pairs = [dict(region="North", category="Audio"), dict(region="East", category="Audio"),
                 dict(region="North", category="Laptops")]
        data = dict(rows=pairs, ranking=dict(per="region"), group_fields=["region"])
        query = resolve_inputs(child, {parent.task_id: data}, caps)
        self.assertEqual(query["group_paths"], pairs)
        data["rows"] = [dict(category="Audio")]
        with self.assertRaises(FilterError):
            resolve_inputs(child, {parent.task_id: data}, caps)
        rows = [dict(product_id=pid) for pid in ["A", "A", "B"]]
        query = resolve_inputs(stock, {child.task_id: dict(rows=rows)}, caps)
        self.assertEqual(tuple(query["products"]), ("A", "B"))
        self.assertIsNone(resolve_inputs(stock, {child.task_id: dict(rows=[])}, caps))

    def test_unsupported_dimension_clarifies_without_retry(self):
        import json
        from app.services.request_contract import RequestParser
        data = screen().model_dump()
        data["rankings"] = [dict(data["rankings"][1], per="category")]
        result = RequestParser().parse(json.dumps(data))
        self.assertTrue(result.clarification_question)

    def test_no_cross_product(self):
        from app.tools.sales_tools import rank_paths
        rank = screen().ranking_for("product")
        products = {"P1": {"category": "Audio"}, "P2": {"category": "Laptops"}}
        rows = [dict(product_id=pid, region=region, category=product["category"], units=10)
                for pid, product in products.items() for region in ("North", "South")]
        paths = [dict(region="North", category="Audio"), dict(region="South", category="Laptops")]
        winners = rank_paths(rows, products, {}, rank, paths)
        self.assertEqual([(r["region"], r["product_id"]) for r in winners], [("North","P1"), ("South","P2")])

    def test_nested_minimum_includes_ties_and_unsold_products(self):
        from app.tools.sales_tools import rank_paths
        rank = screen().ranking_for("product").model_copy(update={"direction":"ascending"})
        products = {p:dict(name=p,category="Audio") for p in ("C","B","A")}
        paths = [dict(region=r,category="Audio") for r in ("East","West")]
        rows = [dict(product_id=p,region="East",category="Audio",units=n)
                for p,n in [("B",2),("A",2),("C",3)]]
        rows.append(dict(product_id="A",region="West",category="Audio",units=1))
        result = rank_paths(rows,products,{},rank,paths)
        self.assertEqual([(r["region"],r["product_id"],r["units"]) for r in result],
                         [("East","A",2),("East","B",2),("West","B",0),("West","C",0)])

    def test_unsupported_stock_scope(self):
        self.assertIn("company-wide", screen(QUESTION.replace("sufficient inventory", "regional inventory")).clarification_question)

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_snapshot(self):
        from app.database.connection import get_database
        db = get_database()
        regions = {c["_id"]: c["region"] for c in db.customers.find()}
        categories = {p["_id"]: p["category"] for p in db.products.find()}
        counts = defaultdict(lambda: defaultdict(Counter))
        totals = Counter()
        for order in db.orders.find({"status": "Delivered"}):
            for line in order["items"]:
                pid = line["product_id"]
                counts[regions[order["customer_id"]]][categories[pid]][pid] += line["quantity"]
                totals[pid] += line["quantity"]
        expected = set()
        for region, groups in counts.items():
            for category in sorted(groups, key=lambda k: (-sum(groups[k].values()), k))[:3]:
                units = groups[category]
                expected.update((region, category, pid, n) for pid, n in units.items() if n == max(units.values()))
        ids = {item[2] for item in expected}
        for suffix in ("", " Recommend what to reorder."):
            req = screen(QUESTION + suffix)
            state = initialize_workflow(uuid4(), req.objective, req)
            with patch("app.services.llm_service.structured_model", side_effect=AssertionError), \
                 patch("app.agents.selection.structured_model", side_effect=AssertionError), \
                 patch("app.agents.dependencies.structured_model", side_effect=AssertionError), \
                 patch("app.agents.insights.ask", side_effect=AssertionError):
                result = await orchestrate(state, lambda *a, **kw: None)
            self.assertEqual(result["status"], "completed", result["errors"])
            tables = list(result["task_results"].values())
            products, = [v["rows"] for v in tables if v.get("ranking", {}).get("entity") == "product"]
            self.assertEqual({(r["region"],r["category"],r["product_id"],r["units"]) for r in products}, expected)
            findings, = [t["findings"] for t in tables if "findings" in t]
            inv = [f for f in findings if f["kind"] == "inventory"]
            self.assertEqual(Counter(f["product_id"] for f in inv), Counter(list(ids)))
            self.assertNotIn("lacks matching", result["final_response"])
            for r in products:
                self.assertIn(r["region"] + " / " + r["category"], result["final_response"])
                self.assertIn(r["product"], result["final_response"])
            if suffix:
                recommendations, = [v["recommendations"] for v in tables if "recommendations" in v]
                self.assertEqual(len(recommendations), len({r["product_id"] for r in recommendations}))
                for item in recommendations:
                    if item["action"] == "reorder_product":
                        self.assertTrue(item["requires_approval"])
                for f in inv:
                    self.assertAlmostEqual(f["evidence"]["daily_units"], totals[f["product_id"]]/365, places=3)
            else:
                self.assertTrue(all("daily_units" not in f["evidence"] for f in inv))
