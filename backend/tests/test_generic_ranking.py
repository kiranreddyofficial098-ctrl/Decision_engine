import os
import unittest
from collections import Counter
from unittest.mock import patch

from app.agents.base import Agent, Capability, Contract
from app.agents.planning_agent import propose
from app.agents.registry import AgentRegistry, registry
from app.orchestration.orchestrator import dispatch
from app.schemas.business_request import BusinessRequest
from app.schemas.ranking import RankingContract
from app.schemas.research import Query
from app.services.llm_service import normalize_period


def spec(entity, metric="units_sold", direction="descending", limit=1, within=None):
    return dict(entity=entity, metric=metric, direction=direction, limit=limit, within=within)


def request(*ranks, text="Rank these results", department="sales"):
    return BusinessRequest(intent="report", departments=[department], rankings=ranks,
                           objective=text, metrics=[], products=[], categories=[],
                           start_date=None, end_date=None, clarification_question=None)


def nested():
    text = "Top two products by revenue within the lowest selling category in the highest profit region"
    return normalize_period(request(spec("product", "revenue", limit=2, within="category"),
                                    spec("category", direction="ascending"),
                                    spec("region", "profit"), text=text), text)


class RankingContracts(unittest.IsolatedAsyncioTestCase):
    def test_default_for_selling_and_explicit_override(self):
        text = "Highest selling product in the lowest selling category"
        req = request(spec("product", "revenue", within="category"), spec("category", direction="ascending"),
                      text=text)
        self.assertEqual(normalize_period(req, text).ranking_for("product").metric, "units_sold")
        explicit = "Highest selling product by revenue in the lowest selling category"
        self.assertEqual(normalize_period(req, explicit).ranking_for("product").metric, "revenue")

    def test_each_region_is_not_a_ranked_parent(self):
        text = "Highest performing category and product in each region by sales"
        req = request(*(spec(entity, "revenue", within="region") for entity in ("category", "product")), text=text)
        normalized = normalize_period(req, text)
        self.assertEqual([(r.per, r.within, r.metric) for r in normalized.rankings],
                         [("region", None, "units_sold")] * 2)
        with self.assertRaises(ValueError):
            request(dict(spec("product"), per="unknown"))

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_per_region_against_delivered_orders(self):
        from app.database.connection import get_database
        from app.orchestration.graph import initialize_workflow
        from app.orchestration.orchestrator import orchestrate
        from uuid import uuid4

        text = "Highest performing category and product in each region by sales"
        req = request(*(dict(spec(entity), per="region") for entity in ("category", "product")), text=text)
        state = initialize_workflow(uuid4(), text, normalize_period(req, text))
        with patch("app.agents.selection.structured_model", side_effect=AssertionError):
            result = await orchestrate(state, lambda *a, **kw: None)
        self.assertEqual(result["status"], "completed", result["errors"])
        db = get_database()
        regions = {c["_id"]: c["region"] for c in db.customers.find()}
        products = {p["_id"]: p for p in db.products.find()}
        totals = {region: {"category": Counter(), "product": Counter()} for region in set(regions.values())}
        for order in db.orders.find({"status": "Delivered"}):
            group = totals[regions[order["customer_id"]]]
            for item in order["items"]:
                pid = item["product_id"]
                group["product"][pid] += item["quantity"]
                group["category"][products[pid]["category"]] += item["quantity"]
        tables = {v["ranking"]["entity"]: v["rows"] for v in result["task_results"].values() if v.get("ranking")}
        for region, groups in totals.items():
            self.assertIn(region, result["final_response"])
            for entity, counts in groups.items():
                winner = min(counts, key=lambda key: (-counts[key], key))
                row, = [r for r in tables[entity] if r["region"] == region]
                self.assertEqual(row["product_id" if entity == "product" else entity], winner)
                self.assertEqual(row["units"], counts[winner])

    async def test_selected_groups_and_combined(self):
        for phrase, expected in [("under each of those categories", "category"),
                                 ("across those categories combined", None)]:
            text = "Top three highest selling categories across all the regions including the top product " + phrase
            req = normalize_period(request(spec("category"), spec("product", within="category"), text=text), text)
            self.assertIsNone(req.clarification_question)
            self.assertEqual(req.ranking_for("product").per, expected)
            self.assertEqual(req.ranking_for("category").limit, 3)
            with patch("app.agents.selection.structured_model", side_effect=AssertionError):
                plan = await propose(req, registry.discover(["sales"]))
            self.assertEqual(len(plan.tasks), 2)
            parent, child = sorted(plan.tasks, key=lambda t: len(t.depends_on))
            self.assertEqual(child.depends_on, [parent.task_id])
            self.assertEqual(child.input_mapping["categories"].source_field, "category_names")

    def test_reverse_order_and_static_partition(self):
        text = "Top two products by profit in each of the top three categories"
        req = normalize_period(request(spec("product", "profit"), spec("category"), text=text), text)
        child = req.ranking_for("product")
        self.assertEqual((child.within, child.per, child.limit, child.metric), ("category", "category", 2, "profit"))
        text = "Top two products in each category"
        req = normalize_period(request(spec("product"), text=text), text)
        self.assertEqual((req.rankings[0].within, req.rankings[0].per), (None, "category"))

    def test_bottom_scope_and_ties(self):
        from app.tools.sales_tools import grouped_sales
        from app.schemas.ranking import Ranking
        catalogue = {key: dict(name=key, category=cat) for key,cat in [("B","x"),("A","x"),("C","y")]}
        rank = Ranking(**spec("product", "revenue", "ascending", 2, "category"), per="category")
        rows = grouped_sales([], catalogue, {}, rank)
        self.assertEqual([(r["category"], r["product_id"]) for r in rows], [("x","A"),("x","B"),("y","C")])
        with self.assertRaises(ValueError):
            request(spec("category"), dict(spec("product", within="category"), per="region"))

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_grouped_workflow(self):
        from app.database.connection import get_database
        from app.orchestration.graph import initialize_workflow
        from app.orchestration.orchestrator import orchestrate
        from uuid import uuid4
        db = get_database()
        categories = {p["_id"]: p["category"] for p in db.products.find()}
        regions = {c["_id"]: c["region"] for c in db.customers.find()}
        orders = list(db.orders.find({"status": "Delivered"}))
        for parent, plural in [("category", "categories"), ("region", "regions")]:
            text = f"Top three highest selling {plural} including the top two products under each of those {plural}"
            req = normalize_period(request(spec(parent), spec("product", within=parent), text=text), text)
            with patch("app.agents.selection.structured_model", side_effect=AssertionError):
                result = await orchestrate(initialize_workflow(uuid4(), text, req), lambda *a, **kw: None)
            self.assertEqual(result["status"], "completed", result["errors"])
            counts = {}
            for order in orders:
                for item in order["items"]:
                    pid = item["product_id"]
                    key = categories[pid] if parent == "category" else regions[order["customer_id"]]
                    counts.setdefault(key, Counter())[pid] += item["quantity"]
            selected = sorted(counts, key=lambda k: (-sum(counts[k].values()), k))[:3]
            expected = {(k,p,counts[k][p]) for k in selected
                        for p in sorted(counts[k], key=lambda p: (-counts[k][p], p))[:2]}
            rows, = [v["rows"] for v in result["task_results"].values()
                     if v.get("ranking") and v["ranking"]["entity"] == "product"]
            self.assertEqual({(r[parent], r["product_id"], r["units"]) for r in rows}, expected)
            for row in rows:
                self.assertIn(row["product"], result["final_response"])

    def test_invalid(self):
        for ranks in [[spec("unknown")], [spec("product", "salary")], [spec("region", limit=0)],
                      [spec("product", direction="down")], [spec("category", limit=7)],
                      [spec("category"), spec("category")], [spec("product", within="category")],
                      [spec("category", within="product"), spec("product", within="category")]]:
            with self.subTest(ranks=ranks), self.assertRaises(ValueError):
                request(*ranks)
        with patch("app.tools.sales_tools.get_database") as db, self.assertRaises(ValueError):
            registry.resolve("sales_agent", "get_category_sales").invoke({"ranking": spec("product")})
        db.assert_not_called()

    def test_out_of_range_count_requests_clarification(self):
        text = "Top 10 categories"
        self.assertTrue(normalize_period(request(text=text), text).clarification_question)

    async def test_independent(self):
        req = request(spec("category", "profit"), spec("product", "revenue", "ascending"))
        with (patch("app.agents.selection.structured_model", side_effect=AssertionError),
              patch("app.agents.dependencies.structured_model", side_effect=AssertionError)):
            plan = await propose(req, registry.discover(["sales"]))
        self.assertEqual(len(plan.tasks), 2)
        self.assertTrue(all(not t.depends_on for t in plan.tasks))

    async def test_nested_filters(self):
        req = nested()
        plan = await propose(req, registry.discover(["sales"]))
        tasks = {t.parameters.ranking.entity: t for t in plan.tasks}
        self.assertEqual(set(tasks["product"].input_mapping), {"categories", "regions"})
        self.assertEqual(tasks["category"].depends_on, [tasks["region"].task_id])
        self.assertEqual(tasks["product"].parameters.ranking.limit, 2)
        self.assertTrue(tasks["category"].parameters.ranking.ascending)
        self.assertEqual(tasks["region"].parameters.ranking.metric, "profit")

    async def test_new_department(self):
        class Payroll(Contract):
            employees: list[dict]

        local = AgentRegistry()
        contract = RankingContract(entity="employee", metrics={"salary": "pay"}, identity="name", maximum=10)
        rows = [dict(name="A", pay=10), dict(name="B", pay=20)]
        cap = Capability(name="payroll", input_schema=Query, output_schema=Payroll, ranking=contract,
                         handler=lambda q: Payroll(employees=contract.sort(rows, q.ranking)))
        local.register(Agent(name="hr_agent", department="hr", description="Payroll", capabilities=(cap,)))
        with patch("app.schemas.business_request.registry", local):
            req = request(spec("employee", "salary"), department="hr")
            plan = await propose(req, local.discover(["hr"]))
            results = await dispatch(plan.tasks, local, lambda *args, **kwargs: None)
        self.assertEqual(results["T1"]["employees"], [rows[1]])

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_nested_against_orders(self):
        from app.database.connection import get_database
        db = get_database()
        people = {c["_id"]: c["region"] for c in db.customers.find()}
        products = {p["_id"]: p["category"] for p in db.products.find()}
        items = [(people[o["customer_id"]], i) for o in db.orders.find({"status": "Delivered"})
                 for i in o["items"]]
        profits = Counter()
        for region, item in items:
            profits[region] += (item["unit_price"].to_decimal()-item["unit_cost"].to_decimal()) * item["quantity"]
        best = max(profits, key=profits.get)
        counts = Counter(dict.fromkeys(products.values(), 0))
        for region, item in items:
            if region == best:
                counts[products[item["product_id"]]] += item["quantity"]
        worst = min(counts, key=lambda c: (counts[c], c))
        revenue = Counter()
        for region, item in items:
            if region == best and products[item["product_id"]] == worst:
                revenue[item["product_id"]] += item["unit_price"].to_decimal() * item["quantity"]
        plan = await propose(nested(), registry.discover(["sales"]))
        results = await dispatch(plan.tasks, registry, lambda *args, **kwargs: None)
        by_entity = {r["ranking"]["entity"]: r["rows"] for r in results.values()}
        self.assertEqual(by_entity["region"][0]["region"], best)
        self.assertEqual(by_entity["category"][0]["category"], worst)
        self.assertEqual([(r["product_id"], r["revenue"]) for r in by_entity["product"]],
                         [(pid, str(revenue[pid])) for pid in sorted(revenue, key=lambda p: (-revenue[p], p))[:2]])
