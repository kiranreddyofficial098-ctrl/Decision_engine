import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from app.services.request_contract import RequestParser
from app.services.llm_service import normalize_period

QUESTION = "Show me all products manufactured by Samsung that are currently in stock."


def parse(message, **changes):
    data = dict(intent="report", objective=message, departments=["inventory"], metrics=["current_stock"],
                products=[], categories=[], start_date=None, end_date=None, clarification_question=None)
    return normalize_period(RequestParser(message).parse(json.dumps({**data, **changes})), message)


class Availability(unittest.IsolatedAsyncioTestCase):
    def test_explicit_scope_overrides_model_question(self):
        for message, brand in [(QUESTION, "Samsung"), ("List all Sony products in stock", "Sony")]:
            req = parse(message, clarification_question=f"Which {brand} products are you interested in?")
            self.assertIsNone(req.clarification_question)
            self.assertEqual(req.products, [brand])
            self.assertEqual(req.conditions[0].operator, "gt")
        for message, question in [("List products in stock", "Which products?"),
                                  (QUESTION, "Which warehouse should I check for these products?")]:
            self.assertEqual(parse(message, clarification_question=question).clarification_question, question)

    def test_brand_and_availability(self):
        req = parse(QUESTION, supplier="Samsung")
        self.assertEqual(req.products, ["Samsung"])
        self.assertIsNone(req.supplier)
        condition, = req.conditions
        self.assertFalse(condition.matches({"current_stock":0}))
        self.assertTrue(condition.matches({"current_stock":1}))
        req = parse("List out-of-stock items supplied by Acme",supplier="Acme")
        self.assertEqual(req.supplier,"Acme")
        self.assertTrue(req.conditions[0].matches({"current_stock":0}))

    def test_other_intents(self):
        for text in ["Show items with fewer than 10 units in stock", "Which items will remain in stock?"]:
            self.assertFalse(parse(text).conditions)

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS")=="1","Requires local snapshot")
    async def test_snapshot(self):
        from app.database.connection import get_database, get_client
        from app.orchestration.graph import initialize_workflow
        from app.orchestration.orchestrator import orchestrate
        db = get_database()
        self.addCleanup(get_client.cache_clear)
        self.addCleanup(db.client.close)
        names = {p["_id"]:p["name"] for p in db.products.find({"brand":"Samsung"})}
        expected = {names[r["product_id"]]:r["current_stock"] for r in db.inventory.find()
                    if r["product_id"] in names and r["current_stock"]>0}
        self.assertTrue(expected)
        req = parse(QUESTION, supplier="Samsung", clarification_question="Which Samsung products are you interested in?")
        with patch("app.agents.insights.ask",side_effect=AssertionError), patch("app.agents.selection.structured_model",side_effect=AssertionError):
            result = await orchestrate(initialize_workflow(uuid4(),QUESTION,req),lambda *a,**kw:None)
        self.assertEqual(result["status"],"completed",result["errors"])
        actual = {f["subject"]:f["evidence"]["stock"] for t in result["task_results"].values()
                  for f in t.get("findings",[]) if f["kind"]=="inventory"}
        self.assertEqual(actual,expected)
