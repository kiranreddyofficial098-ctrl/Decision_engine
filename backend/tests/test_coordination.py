import json
import os
import unittest
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from langchain_core.runnables import RunnableLambda
from app.agents.base import Capability
from app.agents.registry import registry
from app.orchestration.graph import initialize_workflow
from app.orchestration.orchestrator import orchestrate
from app.schemas.business_request import BusinessRequest
from app.schemas.research import Table
from app.services.llm_service import InvalidChoice, understand

TOP = "Show current stock of the top five selling products"
LOW = "Show sales of products below their reorder levels"


def link(source="T1", target="T2", field="product_ids", dest="products"):
    return dict(source_task=source, target_task=target, source_field=field, target_field=dest)


class Coordination(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.barrier = None
        self.events = []
        self.calls = []
        self.inputs = {}
        self.responses = [dict(links=[link()])]
        self.tools = {"sales": ["get_top_selling_products"], "inventory": ["get_stock_levels"]}
        self.rows = [{"product_id": "PRD004"}, {"product_id": "PRD004"}, {"product_id": "PRD002"}]
        self.enterContext(patch("app.agents.demo.sleep"))
        self.enterContext(patch("app.services.llm_service.config.GROQ_API_KEY", "fake"))
        for module in ("selection", "dependencies"):
            self.enterContext(patch(f"app.agents.{module}.structured_model", self.model))

    def model(self, schema, name):
        def respond(prompt):
            text = prompt.to_string()
            self.calls.append((name, text))
            if name == "department_tools":
                data = dict(tools=self.tools["sales" if "sales research agent" in text else "inventory"])
            else:
                data = self.responses.pop(0)
            return SimpleNamespace(content=json.dumps(data))
        return RunnableLambda(respond)

    def read(self, cap, payload):
        query = cap.input_schema.model_validate(payload)
        self.inputs[cap.name] = query
        if self.barrier and not query.products:
            self.barrier.wait(timeout=3)
        if isinstance(self.rows, Exception):
            raise self.rows
        return Table(rows=self.rows, scope="Fixture")

    async def run_goal(self, text=TOP, dependent=False, departments=None, live=False, intent="report"):
        req = BusinessRequest(intent=intent, objective=text, departments=departments or ["sales", "inventory"],
            metrics=[], products=[], categories=[], start_date=None, end_date=None,
            clarification_question=None, requires_dependency_planning=dependent)
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.return_value.content = req.model_dump_json()
            state = initialize_workflow(uuid4(), text, understand(text, []))
            chain.return_value.invoke.assert_called_once()
            self.calls.append(("understand", text))

        def emit(event, tid=None, **kwargs):
            self.events.append((event, tid))

        if live:
            return await orchestrate(state, emit)
        with patch.object(Capability, "invoke", autospec=True, side_effect=self.invoke):
            return await orchestrate(state, emit)

    original = staticmethod(Capability.invoke)

    def invoke(self, cap, payload):
        return self.read(cap, payload) if cap.name.startswith("get_") else self.original(cap, payload)

    async def test_false_negative_and_missing_department(self):
        result = await self.run_goal(departments=["inventory"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.inputs["get_stock_levels"].products, ("PRD004", "PRD002"))
        self.assertLess(self.events.index(("task_completed", "T1")), self.events.index(("task_started", "T2")))

    async def test_reverse(self):
        self.responses = [dict(links=[link("T2", "T1")])]
        await self.run_goal(LOW)
        self.assertEqual(self.inputs["get_sales_history"].products, ("PRD004", "PRD002"))
        self.assertEqual(len(self.calls), 1)

    async def test_parallel(self):
        self.barrier = Barrier(2)
        await self.run_goal("Monthly sales and current stock")
        self.assertEqual(len(self.calls), 1)
        self.assertLess(self.events.index(("task_started", "T2")), self.events.index(("task_completed", "T1")))

    async def test_period_is_not_a_product_dependency(self):
        await self.run_goal("Total sales for last month and low stock products")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.inputs["get_revenue"].products, ())

    async def test_mixed(self):
        self.barrier = Barrier(2)
        self.tools["sales"].append("get_revenue")
        self.responses = [dict(links=[link(target="T3")])]
        await self.run_goal(TOP + " and independently report total revenue", True)
        self.assertEqual(self.inputs["get_revenue"].products, ())
        self.assertEqual(len(self.inputs["get_stock_levels"].products), 2)
        self.assertLess(self.events.index(("task_started", "T2")), self.events.index(("task_completed", "T1")))

    async def test_selection_correction_is_local(self):
        self.tools["sales"] = ["bogus"]
        with self.assertRaises(InvalidChoice):
            await self.run_goal("Compare sales and inventory", intent="recommendation")
        selections = [prompt for name, prompt in self.calls if name == "department_tools"]
        self.assertEqual(len(selections), 3)
        self.assertTrue(any("bogus" in p and "Select distinct tools" in p for p in selections))

    async def test_same_department(self):
        self.tools["sales"].append("get_sales_history")
        await self.run_goal("Top five selling products and their monthly sales", True, ["sales"])
        self.assertEqual(len(self.inputs["get_sales_history"].products), 2)

    async def test_selection_budget(self):
        await self.run_goal("Compare top selling products and current stock", intent="recommendation")
        self.assertEqual(len(self.calls), 3)
        self.calls.clear()
        await self.run_goal(TOP, True, intent="recommendation")
        self.assertEqual(len(self.calls), 3)

    async def test_correction_only_repeats_links(self):
        self.tools["sales"].append("get_revenue")
        self.responses = [dict(links=[link(target="T3"), link("T3", "T1")]), dict(links=[link(target="T3")])]
        await self.run_goal(TOP + " and independently report total revenue", True, intent="recommendation")
        self.assertEqual(len(self.calls), 5)
        self.assertIn("Circular dependency", self.calls[-1][1])
        self.assertIn('"source_task": "T3"', self.calls[-1][1])
        self.assertEqual(self.events.count(("plan_retry", None)), 1)

    async def test_invalid_links_never_dispatch(self):
        self.tools["sales"].append("get_revenue")
        for links in [[], [link("T9")], [link(target="T9")], [link(field="units")],
                      [link(dest="monthly")], [link(), link()], [link("T2", "T1")], [link("T2")]]:
            self.responses = [dict(links=links)] * 2
            with self.subTest(links=links), self.assertRaises(InvalidChoice):
                await self.run_goal(TOP + " and independently report total revenue", True, intent="recommendation")
            self.assertFalse(self.responses)
            self.assertFalse(self.inputs)

    async def test_empty(self):
        self.rows = []
        result = await self.run_goal()
        self.assertEqual(result["status"], "completed")
        self.assertNotIn("get_stock_levels", self.inputs)
        self.assertIn(("task_empty", "T2"), self.events)

    async def test_failed(self):
        self.rows = RuntimeError()
        result = await self.run_goal()
        self.assertEqual(result["status"], "failed")
        for tid in ("T2", "T3", "T4"):
            self.assertIn(("task_skipped", tid), self.events)

    async def test_incomplete(self):
        self.rows = [{"units": 4}]
        result = await self.run_goal()
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("get_stock_levels", self.inputs)

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires standard MongoDB snapshot")
    async def test_snapshot(self):
        result = await self.run_goal("Current stock of top 3 selling products", True, live=True)
        ranked = result["task_results"]["T1"]["rows"]
        stock = result["task_results"]["T2"]["rows"]
        full = registry.resolve("sales_agent", "get_sales_history").invoke({}).rows
        expected = sorted(full, key=lambda row: (-row.units, row.product_id))[:3]
        self.assertEqual(len(ranked), 3)
        self.assertEqual([row["product_id"] for row in ranked], [r.product_id for r in expected])
        self.assertEqual({row["product_id"] for row in stock}, {r.product_id for r in expected})
        self.responses = [dict(links=[link("T2", "T1")])]
        result = await self.run_goal(LOW, live=True)
        low = {row["product_id"] for row in result["task_results"]["T2"]["rows"]}
        actual = result["task_results"]["T1"]["rows"]
        self.assertTrue(actual)
        self.assertEqual({row["product_id"] for row in actual}, low & {r.product_id for r in full})
