"""Test route boundaries and model-planned combinations without network calls."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from langchain_core.runnables import RunnableLambda

from app.agents.demo import demo_registry
from app.agents.planning_agent import propose
from app.agents.registry import registry
from app.agents.selection import choose
from app.agents.workflows import match_route, SUPPLY, RANK
from app.orchestration.plan_validator import validate
from app.schemas.business_request import BusinessRequest


def request(text, **changes):
    data = dict(intent="report", objective=text, departments=["sales", "inventory"], metrics=[],
                products=[], categories=[], start_date=None, end_date=None, clarification_question=None)
    return BusinessRequest(**(data | changes))


class RouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.departments = registry.discover(["sales", "inventory"])
        self.calls = []
        self.tools = {}
        self.links = []
        for module in ["selection", "dependencies"]:
            self.enterContext(patch(f"app.agents.{module}.structured_model", self.model))

    def model(self, schema, name):
        def answer(prompt):
            text = prompt.to_string()
            self.calls.append((name, text))
            if name == "department_tools":
                dept = "sales" if "sales research agent" in text else "inventory"
                data = {"tools": self.tools[dept]}
            else:
                data = {"links": [dict(source_task=a, target_task=b, source_field=out, target_field=dest)
                                  for a, b, out, dest in self.links]}
            return SimpleNamespace(content=json.dumps(data))
        return RunnableLambda(answer)

    async def plan(self, req):
        agents = demo_registry(self.departments, live=True, request=req)
        candidates = agents.discover(list(agents.departments))
        if req.intent != "recommendation":
            candidates = [a for a in candidates if a.name != "decision_agent"]
        plan = await propose(req, candidates)
        validate(plan, agents, req.intent == "recommendation")
        return {t.capability: t for t in plan.tasks}

    async def test_registered_supply_and_permissions(self):
        req = request("What should we reorder?", intent="recommendation")
        tasks = await self.plan(req)
        self.assertTrue(set(SUPPLY) <= tasks.keys())
        self.assertFalse(self.calls)
        sales, inventory = self.departments
        blocked = inventory.model_copy(update={"capabilities": tuple(
            c.model_copy(update={"permission": "write"}) if c.name == SUPPLY[0] else c
            for c in inventory.capabilities)})
        self.assertIsNone(match_route(req, [sales, blocked])[0])
        self.assertIsNone(match_route(req.model_copy(update={"intent":"write"}), self.departments)[0])

    async def test_extra_objective_falls_back_without_losing_independent_measure(self):
        req = request("Rank products across categories for replenishment and independently show total revenue",
                      intent="recommendation", metrics=["reorder_quantity", "revenue"], rankings=[dict(entity="category", metric="units_sold", direction="descending", limit=2), dict(entity="product", metric="units_sold", direction="descending", limit=4, within="category")], requires_dependency_planning=True)
        self.tools = {"sales":["get_category_sales", RANK, "get_revenue"], "inventory":list(SUPPLY)}
        self.links = [("T1", "T2", "category_names", "categories")]
        self.links.extend(("T2", tid, "product_ids", "products") for tid in ["T4", "T5", "T6"])
        tasks = await self.plan(req)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(tasks["get_revenue"].depends_on, [])
        self.assertEqual(tasks[RANK].input_mapping["categories"].source_task, "T1")
        self.assertEqual(tasks["get_incoming_stock"].depends_on, ["T2"])

    async def test_mixed_answer_preserves_measure_identity(self):
        from app.agents.insights import analyze, decide
        from app.agents.response import respond
        from app.schemas.insights import SharedInput
        req = request("Rank products and independently show total revenue", intent="recommendation", rankings=[dict(entity="product", metric="units_sold", direction="descending", limit=1)])
        payload = SharedInput(instruction="test", tools={"T1":"get_category_sales", "T2":RANK, "T3":"get_revenue"},
            upstream={key: dict(scope="sample", rows=[dict(units=2, revenue=100, **row)])
                      for key, row in [("T1",dict(category="Audio")), ("T2",dict(product_id="P", product="Headphones")),
                                       ("T3",{})]})
        analysis = await analyze(req, payload, None)
        result = await decide(req, SharedInput(instruction="test", upstream={"T4":analysis.model_dump()}), None)
        answer = respond(SharedInput(instruction="test", upstream={"T5":result.model_dump()}))
        self.assertIn("Audio.", answer.message)
        self.assertIn("All sales — units 2, revenue ₹100", answer.message)
        self.assertNotIn("Audio, All sales", answer.message)

    async def test_unfamiliar_relational_filter(self):
        self.links = [("T2","T1","product_ids","products")]
        tasks = await self.plan(request("Catalogue details for items with outstanding deliveries"))
        self.assertEqual(tasks["get_product_details"].depends_on, ["T2"])
        self.assertEqual(len(self.calls), 1)
        self.assertIn("purpose", self.calls[0][1])

    async def test_filter_is_not_grouping(self):
        req = request("Top selling product in North region under Laptop category",
                      departments=["sales"], region="North", categories=["Laptops"], rankings=[dict(entity="product", metric="units_sold", direction="descending", limit=1)])
        selected = await choose(self.departments[0], req)
        self.assertEqual([(c.name, mode) for c, mode in selected], [(RANK, "direct")])
        self.assertFalse(self.calls)

    async def test_model_selection_does_not_restore_discarded_keyword_matches(self):
        self.tools["sales"] = ["get_product_details"]
        result = await choose(self.departments[0], request(
            "Show unit price and catalogue details, exclude revenue", departments=["sales"]))
        self.assertEqual([c.name for c, _ in result], ["get_product_details"])
        self.assertEqual(len(self.calls), 1)
