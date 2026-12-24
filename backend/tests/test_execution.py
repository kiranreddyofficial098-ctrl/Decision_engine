import asyncio
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
from bson import Decimal128

from app.agents import execution
from app.core import config
from app.main import app
from app.orchestration.events import lookup, remember
from app.orchestration.graph import initialize_workflow
from app.schemas.business_request import BusinessRequest
from app.schemas.purchase_order import PurchaseOrder


class Ledger:
    def __init__(self):
        self.docs = {}

    def insert_one(self, doc):
        assert doc["_id"] not in self.docs
        self.docs[doc["_id"]] = deepcopy(doc)

    def find_one(self, query):
        return deepcopy(self.docs.get(query["_id"]))

    def update_one(self, query, change):
        doc = self.docs[query["_id"]]
        match = all(doc[k] == v for k, v in query.items())
        if match:
            doc.update(change["$set"])
            doc["audit"].extend(change["$push"]["audit"]["$each"])
        return SimpleNamespace(modified_count=int(match))


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.enterContext(patch.object(config, "ADMIN_KEY", "test-admin"))
        self.headers = {"Authorization": "Bearer test-admin"}
        self.store = Ledger()
        self.enterContext(patch.object(execution, "ledger", return_value=self.store))
        self.db = self.enterContext(patch.object(execution, "get_database")).return_value
        product = dict(_id="PRD008", name="Google Pixel 8a", supplier_id="S", cost_price=Decimal128("20000"))
        self.db.products.find_one.return_value = product
        self.db.suppliers.find_one.return_value = dict(_id="S", name="Supplier", lead_time_days=5)
        self.db.inventory.find_one.return_value = dict(current_stock=16, max_stock_level=50)
        self.db.purchase_orders.find.return_value = []
        self.enterContext(patch.object(execution, "products", return_value={"PRD008":product}))
        req = BusinessRequest(intent="write", objective="Order 3 units of PRD008", departments=["inventory"],
            products=["PRD008"], categories=[], metrics=[], start_date=None, end_date=None,
            write_action="purchase_order", order_quantity=3, clarification_question=None)
        self.state = initialize_workflow(uuid4(), req.objective, req)
        remember(self.state)
        self.job = lookup(self.state.workflow_id)
        self.job.start()
        await self.job.runner
        self.assertEqual(self.job.state.status, "waiting_for_approval", self.job.state.errors)
        self.key, = self.store.docs
        self.doc = self.store.docs[self.key]
        self.assertNotIn("order", self.doc)
        self.path = f"/reviews/{self.state.workflow_id}/{self.key}"

    async def review(self, action="approve", **changes):
        return await self.client.post(self.path, headers=self.headers, json=dict(decision=action, **changes))

    async def test_auth_tamper_and_binding(self):
        response = await self.client.post(self.path, json={"decision":"approve"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual((await self.review(quantity=4)).status_code, 422)
        response = await self.client.post(f"/reviews/{uuid4()}/{self.key}", headers=self.headers,
                                          json={"decision":"approve"})
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("order", self.doc)

    async def test_concurrent_approval(self):
        responses = await asyncio.gather(self.review(), self.review())
        self.assertEqual(sorted(r.status_code for r in responses), [200,409])
        order = PurchaseOrder.model_validate(self.doc["order"])
        self.assertEqual(order.items[0].quantity, 3)
        self.assertEqual(order.supplier_id, "S")
        self.assertEqual(self.job.state.status, "completed")
        self.assertEqual([a["event"] for a in self.doc["audit"]], ["proposed","approved","executed"])
        self.db.purchase_orders.insert_one.assert_not_called()
        self.db.inventory.update_one.assert_not_called()

    async def test_reject(self):
        self.assertEqual((await self.review("reject")).status_code, 200)
        self.assertEqual(self.doc["status"], "rejected")
        self.assertNotIn("order", self.doc)
        self.assertEqual((await self.review()).status_code, 409)

    async def test_stale(self):
        self.db.inventory.find_one.return_value["current_stock"] = 20
        self.assertEqual((await self.review()).json()["status"], "stale")
        self.assertNotIn("order", self.doc)

    async def test_resume_without_job(self):
        with patch("app.api.reviews.lookup", return_value=None):
            self.assertEqual((await self.review()).json()["status"], "executed")
            self.assertEqual((await self.review()).status_code, 409)

    async def test_recommendation_proposal(self):
        from app.schemas.insights import Analysis, Finding
        from app.agents.insights import candidates
        self.state.business_request.intent = "recommendation"
        analysis = Analysis(methods=["replenishment"], findings=[
            Finding(finding_id="F1", subject="Google Pixel 8a", kind="inventory",
                    severity="high", product_id="PRD008", sources=["T1","T2"],
                    evidence=dict(shortfall=3, incoming_in_time=0, maximum=50, stock=16, stockout_risk="no"))],
            limitations=[], period="test")
        data = {"task_results":{"T1":analysis.model_dump(),
                "T2":dict(recommendations=list(candidates(analysis).values()), limitations=[], basis="rules")}}
        proposals, warnings = execution.propose_orders(self.state, data)
        self.assertFalse(warnings)
        self.assertEqual(proposals[0].source, "recommendation")
        self.assertEqual(proposals[0].quantity, 3)

    async def test_capacity(self):
        self.state.business_request.order_quantity = 35
        proposals, issues = execution.propose_orders(self.state, {})
        self.assertFalse(proposals)
        self.assertTrue(issues)

