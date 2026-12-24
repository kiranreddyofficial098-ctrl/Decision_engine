import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError

from app.agents.registry import registry
from app.agents.selection import choose
from app.agents.planning_agent import propose
from app.agents.demo import demo_registry
from app.schemas.research import FilterError, Query
from app.schemas.business_request import BusinessRequest
from app.orchestration.plan_validator import validate
from app.tools.product_tools import find_ids
from app.services.llm_service import normalize_period


class RoutingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = registry.discover(["inventory"])[0]
        self.request = BusinessRequest(intent="report", objective="Show current stock",
            departments=["inventory"], metrics=[], products=["PRD004"], categories=[],
            start_date=None, end_date=None, clarification_question=None)

    async def test_direct(self):
        with patch("app.agents.selection.structured_model") as model:
            choices = await choose(self.agent, self.request)
            model.assert_not_called()
        self.assertEqual(choices[0][0].name, "get_stock_levels")

    async def test_multiple_and_unregistered(self):
        self.request.objective = "Show current stock and supplier"
        with patch("app.agents.selection.PROMPT") as prompt, patch("app.agents.selection.structured_model"):
            invoke = AsyncMock(return_value=SimpleNamespace(
                content='{"tools":["get_stock_levels","get_supplier_details"]}'))
            prompt.__or__.return_value.ainvoke = invoke
            agents = demo_registry([self.agent], live=True)
            candidates = [a for a in agents.discover(list(agents.departments)) if a.name != "decision_agent"]
            plan = await propose(self.request, candidates)
            validate(plan, agents, False)
            self.assertEqual(plan.tasks[2].depends_on, ["T1", "T2"])
            self.assertEqual(plan.tasks[0].parameters.products, ("PRD004",))
            invoke.return_value = SimpleNamespace(content='{"tools":["get_revenue"]}')
            with self.assertRaises(ValueError):
                await choose(self.agent, self.request)

    def test_exact_days_and_trends(self):
        request = normalize_period(self.request, "Rising sales over the last 90 days")
        self.assertEqual((request.start_date, request.end_date), ("2026-09-02", "2026-11-30"))
        self.assertTrue(request.monthly)

    def test_invalid_filters(self):
        with self.assertRaises(ValidationError):
            Query(start_date="2026-10-01", end_date="2026-09-30")
        with self.assertRaises(ValidationError):
            Query(products=[{"$ne": ""}])
        with self.assertRaises(FilterError):
            find_ids([], ["unknown"], ("name",), "product")


@unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires standard MongoDB snapshot")
class SnapshotTests(unittest.TestCase):
    def rows(self, name, **params):
        agent = next(a for a in registry.discover(list(registry.departments))
                     if any(c.name == name for c in a.capabilities))
        return registry.resolve(agent.name, name).invoke(params).rows

    def test_delivered_totals(self):
        totals, = self.rows("get_revenue")
        self.assertEqual((totals.units, totals.revenue, totals.profit), (5579, 141673950, 31248070))
        for tool in ("get_regional_sales", "get_category_sales"):
            self.assertEqual(sum(r.revenue for r in self.rows(tool)), totals.revenue)
        orders = self.rows("get_customer_orders", customer="CUS099")
        self.assertTrue(any(r.order_id == "ORD00001" and r.revenue == 5999 for r in orders))

    def test_catalogue_and_history(self):
        self.assertEqual(len(self.rows("get_product_details", categories=["Smartphones"])), 10)
        rows = self.rows("get_sales_history", products=["Samsung Galaxy S24"],
                         monthly=True, start_date="2026-09-01")
        self.assertEqual([r.units for r in rows], [5, 4, 3])
        with self.assertRaises(FilterError):
            self.rows("get_stock_levels", products=["PRD999"])

    def test_stock_and_receipts(self):
        self.assertEqual(self.rows("get_overstocked_products")[0].stock, 80)
        self.assertIn("PRD002", [r.product_id for r in self.rows("get_low_stock_products")])
        self.assertEqual(sum(r.units for r in self.rows("get_stock_history", products=["PRD001"])), 80)
        self.assertEqual(len(self.rows("get_purchase_orders")), 151)
        filters = {"products": ["Redmi Note 13"]}
        self.assertEqual(self.rows("get_supplier_details", **filters)[0].lead_days, 4)
        self.assertEqual(self.rows("get_stock_levels", **filters)[0].stock, 4)
        self.assertEqual(self.rows("get_incoming_stock", **filters)[0].units, 25)
