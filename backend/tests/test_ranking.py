import os
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from uuid import uuid4

from langchain_core.runnables import RunnableLambda
from app.schemas.ranking import Ranking
from app.orchestration.graph import initialize_workflow
from app.orchestration.orchestrator import orchestrate
from app.schemas.business_request import BusinessRequest
from app.schemas.insights import SharedInput
from app.schemas.research import Query
from app.services.llm_service import normalize_period
from app.tools.sales_tools import rank_sales
from app.tools.analysis import calculate

QUESTION = "Can you check if we have excess stock for the lowest performing product based on sales?"


def goal(text=QUESTION):
    return normalize_period(BusinessRequest(intent="report", objective=text, departments=["inventory"],
        metrics=[], products=[], categories=[], start_date=None, end_date=None, clarification_question=None), text)


class RankingTests(unittest.IsolatedAsyncioTestCase):
    def test_distinct_counts(self):
        req = goal("Top two products across the top three categories and check if I should reorder stock")
        self.assertEqual((req.ranking_for("product").limit, req.ranking_for("category").limit, req.intent), (2, 3, "recommendation"))

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_category_replenishment(self):
        req = goal("Find the top three best selling products across the top three best selling categories and see if I have to reorder stock")
        state = initialize_workflow(uuid4(), req.objective, req)
        result = await orchestrate(state, lambda *a, **kw: None)
        self.assertEqual(result["status"], "completed", result["errors"])
        rows = result["task_results"]
        tasks = {t.capability: t for t in result["plan"].tasks}
        cat = tasks["get_category_sales"]
        rank = tasks["get_top_selling_products"]
        self.assertEqual(rank.depends_on, [cat.task_id])
        self.assertEqual([r["category"] for r in rows[cat.task_id]["rows"]], ["Smartphones","Laptops","Audio"])
        self.assertEqual([r["units"] for r in rows[rank.task_id]["rows"]], [192,144,130])
        for name in ["get_stock_levels", "get_supplier_details", "get_incoming_stock"]:
            self.assertEqual(tasks[name].depends_on, [rank.task_id])
        self.assertIn("reorder 9 units", result["final_response"])
        self.assertEqual(result["final_response"].count("no reorder needed"), 2)

    def test_independent_directions(self):
        for product in ("highest", "lowest"):
            for category in ("highest", "lowest"):
                req = goal(f"Should we reorder the {product} selling product in the {category} selling category?")
                self.assertEqual((req.ranking_for("product").limit, req.ranking_for("category").limit), (1, 1))
                self.assertEqual(req.ranking_for("product").direction, "ascending" if product == "lowest" else "descending")
                self.assertEqual(req.ranking_for("category").direction, "ascending" if category == "lowest" else "descending")
        req = goal("Within the bottom two categories, should we reorder the top three products?")
        self.assertEqual((req.ranking_for("product").limit, req.ranking_for("category").limit, req.ranking_for("product").direction, req.ranking_for("category").direction),
                         (3, 2, "descending", "ascending"))

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_mixed_ranking_reorder(self):
        for product, category, group, name, units in [
            ("highest", "lowest", "Wearables", "Apple Watch SE", 115),
            ("lowest", "highest", "Smartphones", "Google Pixel 8a", 81),
        ]:
            req = goal(f"Should we reorder the {product} selling product in the {category} selling category?")
            state = initialize_workflow(uuid4(), req.objective, req)
            result = await orchestrate(state, lambda *a, **kw: None)
            self.assertEqual(result["status"], "completed", result["errors"])
            rows = result["task_results"]
            tasks = {t.capability: t for t in result["plan"].tasks}
            cat = tasks["get_category_sales"]
            rank = tasks["get_top_selling_products"]
            self.assertEqual(rows[cat.task_id]["rows"][0]["category"], group)
            item, = rows[rank.task_id]["rows"]
            self.assertEqual((item["product"], item["units"]), (name, units))
            self.assertIn("no reorder needed", result["final_response"])
            self.assertFalse(rows[tasks["recommend"].task_id]["recommendations"])

    def test_sort(self):
        rows = [dict(product_id="B", units=1, revenue=20, profit=-5),
                dict(product_id="A", units=1, revenue=10, profit=4)]
        catalogue = {k: dict(name=k, category="Test") for k in "ABC"}
        for metric, descending, ascending in [("units_sold", "A", "C"), ("revenue", "B", "C"), ("profit", "A", "B")]:
            for direction, expected in [("ascending", ascending), ("descending", descending)]:
                q = Ranking(entity="product", metric=metric, direction=direction, limit=1)
                self.assertEqual(rank_sales(rows, catalogue, {}, q)[0]["product_id"], expected)

    def test_options(self):
        self.assertEqual(goal("Bottom 3 products by profit").ranking_for("product"),
                         Ranking(entity="product", direction="ascending", limit=3, metric="profit"))
        self.assertEqual(goal("Highest selling product by revenue").ranking_for("product"),
                         Ranking(entity="product", direction="descending", limit=1, metric="revenue"))

    async def test_profit_ranking_only(self):
        from app.agents.selection import choose
        from app.agents.sales_agent import sales_agent
        result = await choose(sales_agent, goal("Bottom 3 products by profit"))
        self.assertEqual([(c.name, mode) for c, mode in result], [("get_top_selling_products", "direct")])

    def test_alternate_stock_checks(self):
        for text in ["Is the lowest selling product overstocked?",
                     "Check excess inventory for our highest performing product",
                     "Do the bottom 3 products have excess stock?"]:
            self.assertTrue(goal(text).requires_dependency_planning, text)
        self.assertFalse(goal("Compare top selling products and current stock").requires_dependency_planning)

    def test_filter(self):
        payload = SharedInput(instruction="check", tools={"T1":"get_top_selling_products","T2":"get_stock_levels"},
            upstream={"T1":dict(scope="Rank", rows=[dict(product_id="A", units=10, revenue=20)]),
                      "T2":dict(scope="Stock", rows=[dict(product_id="B", stock=20, maximum=10, reorder=1)])})
        result = calculate(goal(), payload, {"summary"})
        self.assertEqual(len(result.findings), 1)
        self.assertIn("unknown", result.limitations[-1])
        payload.upstream["T2"]["rows"].append(dict(product_id="A", stock=25, maximum=10, reorder=1))
        result = calculate(goal(), payload, {"summary"})
        self.assertEqual([f.product_id for f in result.findings], ["A","A"])
        self.assertEqual(result.findings[-1].evidence["excess_units"], 15)

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_laptop_job(self):
        from app.orchestration.events import Job
        from app.schemas.execution_plan import ExecutionPlan
        text = "Can you check if we have enough stock for the top selling product in the laptop category?"
        req = goal(text)
        req.departments = ["sales", "inventory"]
        req.categories = ["Laptops"]
        job = Job(initialize_workflow(uuid4(), text, req))
        response = '{"links":[{"source_task":"T1","source_field":"product_ids","target_task":"T2","target_field":"products"}]}'
        model = RunnableLambda(lambda _: SimpleNamespace(content=response))
        with patch("app.agents.dependencies.structured_model", return_value=model):
            job.start()
            await job.runner
        self.assertEqual(job.state.status, "completed", job.state.errors)
        self.assertIsInstance(job.state.business_request, BusinessRequest)
        self.assertIsInstance(job.state.plan, ExecutionPlan)
        self.assertIn("reorder level", job.snapshot()["final_response"])
        self.assertEqual(len(job.state.task_results["T2"]["rows"]), 1)

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_pixel(self):
        req = goal()
        self.assertEqual(req.intent, "analysis")
        self.assertTrue(req.requires_dependency_planning)
        state = initialize_workflow(uuid4(), QUESTION, req)
        response = '{"links":[{"source_task":"T1","source_field":"product_ids","target_task":"T2","target_field":"products"}]}'
        model = RunnableLambda(lambda _: SimpleNamespace(content=response))
        with patch("app.agents.dependencies.structured_model", return_value=model), patch("app.agents.demo.sleep"):
            result = await orchestrate(state, lambda *a, **kw: None)
        self.assertEqual(result["status"], "completed", result["errors"])
        tables = result["task_results"]
        self.assertEqual(len(tables["T2"]["rows"]), 1)
        sales, stock = tables["T3"]["findings"]
        self.assertEqual(sales["subject"], "Google Pixel 8a")
        self.assertEqual(sales["product_id"], stock["product_id"])
        self.assertEqual(sales["evidence"]["units"], 81)
        self.assertEqual(stock["evidence"]["excess_stock"], "no")
        self.assertEqual(stock["evidence"]["stock"], 16)
        self.assertEqual(stock["evidence"]["maximum"], 50)
