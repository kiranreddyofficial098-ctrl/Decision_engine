"""Phase 7 routing, parameter isolation and end-to-end read-only checks."""
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from app.agents.demo import demo_registry
from app.agents.planning_agent import propose
from app.agents.registry import registry
from app.agents.workflows import REGISTRY, match_route
from app.orchestration.graph import initialize_workflow
from app.orchestration.orchestrator import orchestrate
from app.orchestration.plan_validator import validate
from app.schemas.business_request import BusinessRequest


def goal(text, departments, intent="report", **changes):
    return BusinessRequest(**(dict(objective=text, departments=departments.split(), intent=intent,
        products=[], categories=[], metrics=[], start_date="2026-09-01", end_date="2026-11-30",
        clarification_question=None) | changes))


def examples():
    return {
        "monthly_sales": goal("Monthly sales report", "sales", metrics=["revenue"]),
        "low_stock": goal("Show low stock products", "inventory", metrics=["current_stock"]),
        "inventory_summary": goal("Current inventory summary", "inventory"),
        "supplier_lookup": goal("Find the supplier and lead time", "inventory", products=["PRD002"]),
        "sales_performance": goal("Find products with declining sales", "sales", "analysis", monthly=True),
        "excess_inventory": goal("Check sales trends for products with excess inventory", "sales inventory",
                                 "analysis", monthly=True, requires_dependency_planning=True),
        "product_comparison": goal("Compare sales, margin and stock", "sales inventory", "analysis",
                                   products=["PRD001","PRD008"]),
        "replenishment": goal("Should we reorder?", "inventory sales", "recommendation", products=["PRD008"]),
        "category_ranking": goal("Recommend replenishment for top products across categories", "sales inventory",
                                 "recommendation", rankings=[dict(entity="category", metric="units_sold", direction="descending", limit=3), dict(entity="product", metric="units_sold", direction="descending", limit=2, within="category")], requires_dependency_planning=True),
    }


class Templates(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.choose = self.enterContext(patch("app.agents.planning_agent.choose", side_effect=AssertionError))
        self.connect = self.enterContext(patch("app.agents.planning_agent.connect", side_effect=AssertionError))

    async def plan(self, req):
        agents = demo_registry(registry.discover(req.departments), live=True, request=req)
        candidates = agents.discover(list(agents.departments))
        recommend = req.intent == "recommendation"
        if not recommend:
            candidates = [a for a in candidates if a.name != "decision_agent"]
        plan = await propose(req, candidates)
        validate(plan, agents, recommend)
        return plan, agents

    async def test_every_template_bypasses_model_planning(self):
        self.assertEqual(set(examples()), {r.name for r in REGISTRY})
        for key, req in examples().items():
            with self.subTest(key=key):
                req.workflow_hint = key
                plan, _ = await self.plan(req)
                self.assertEqual(plan.template, key)
        self.choose.assert_not_awaited()
        self.connect.assert_not_awaited()

    async def test_filters_are_per_run(self):
        a, _ = await self.plan(goal("Monthly sales report", "sales", categories=["Laptops"], region="North"))
        b, _ = await self.plan(goal("Monthly sales report", "sales", products=["PRD008"]))
        first, second = a.tasks[0].parameters, b.tasks[0].parameters
        self.assertTrue(first.monthly)
        self.assertEqual(first.start_date.isoformat(), "2026-09-01")
        self.assertEqual(first.categories, ("Laptops",))
        self.assertEqual(first.region, "North")
        self.assertEqual(second.products, ("PRD008",))
        self.assertFalse(second.region or second.categories)

    async def test_sales_period_is_not_a_product_selector(self):
        for period in ("November", "last quarter"):
            req = goal(f"Recommend which products to reorder based on {period} sales.",
                       "sales inventory", "recommendation", start_date="2026-11-01",
                       metrics=["units_sold", "current_stock", "low_stock"], requires_dependency_planning=True)
            plan, _ = await self.plan(req)
            self.assertEqual(plan.template, "replenishment")
            reads = [task for task in plan.tasks if task.parameters]
            self.assertEqual({t.capability for t in reads}, {"get_sales_history", "get_stock_levels",
                                                           "get_supplier_details", "get_incoming_stock"})
            self.assertFalse(any(t.depends_on or t.parameters.ranking for t in reads))
            req.objective = "Recommend which products with declining sales to reorder based on November sales"
            self.assertIsNone(match_route(req, registry.discover(req.departments))[0])

    async def test_dependency_flag_alone_does_not_invalidate_parallel_templates(self):
        for name in ("monthly_sales", "replenishment", "inventory_summary"):
            req = examples()[name].model_copy(update={"requires_dependency_planning": True})
            plan, _ = await self.plan(req)
            self.assertEqual(plan.template, name)

    async def test_tampering(self):
        plan, agents = await self.plan(examples()["excess_inventory"])
        history = next(t for t in plan.tasks if t.capability == "get_sales_history")
        history.depends_on.clear()
        history.input_mapping.clear()
        with self.assertRaisesRegex(ValueError, "template bindings"):
            validate(plan, agents, False)
        plan.template = "unknown"
        with self.assertRaisesRegex(ValueError, "template"):
            validate(plan, agents, False)

    def test_reject_partial_or_unsafe_matches(self):
        for change in (dict(intent="write"), dict(clarification_question="Which period?"),
                       dict(metrics=["customer_orders"]), dict(workflow_hint="supplier_lookup"),
                       dict(population="subset"), dict(objective="Monthly sales plus returns")):
            req = examples()["monthly_sales"].model_copy(update=change)
            with self.subTest(change=change):
                self.assertIsNone(match_route(req, registry.discover(req.departments))[0])

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires standard snapshot")
    async def test_snapshot(self):
        for key, req in examples().items():
            with self.subTest(key=key), patch("app.agents.insights.structured_model", side_effect=AssertionError):
                state = initialize_workflow(uuid4(), req.objective, req)
                out = await orchestrate(state, lambda *args, **kwargs: None)
                self.assertEqual(out["status"], "completed", out["errors"])
                self.assertEqual(out["plan"].template, key)
                results = out["task_results"]
                info = next(data for data in results.values() if "findings" in data)
                if key == "monthly_sales":
                    self.assertEqual([r["month"] for r in results["T1"]["rows"]], ["2026-09","2026-10","2026-11"])
                if key == "product_comparison":
                    self.assertEqual(len(info["findings"]), 2)
                    for f in info["findings"]:
                        self.assertEqual(len(f["sources"]), 2)
                        self.assertTrue({"gross_margin_pct","stock","units"} <= f["evidence"].keys())
                if key == "sales_performance":
                    self.assertTrue(info["findings"])
                    self.assertTrue(all(f["evidence"]["units_change_pct"] < 0 for f in info["findings"]))
                if key == "excess_inventory":
                    stock = {r["product_id"] for r in results["T2"]["rows"]}
                    self.assertTrue(stock)
                    self.assertTrue(all(r["product_id"] in stock for r in results["T1"]["rows"]))
                if key == "inventory_summary":
                    self.assertIn("50 products", out["final_response"])

