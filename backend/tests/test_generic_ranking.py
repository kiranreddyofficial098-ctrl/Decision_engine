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
