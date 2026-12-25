import os
import unittest
from unittest.mock import patch

from app.agents.catalogue_views import browse
from app.schemas.chat import ChatInput
from app.services.conversation_service import chat
from app.orchestration.orchestrator import orchestrate


class Catalogue(unittest.IsolatedAsyncioTestCase):
    def test_browse_scope(self):
        for query in ("What categories do we have?", "List our product categories"):
            self.assertEqual(browse(query).metrics, ["catalogue_categories"])
        for query in ("What products and categories do we sell?", "List all items", "Show products by category"):
            self.assertEqual(browse(query).metrics, ["catalogue_products"])
        for query in ("Best selling categories", "List products in stock", "Show categories by sales",
                      "Show products from Samsung", "Order products", "Show their products"):
            self.assertIsNone(browse(query))

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_catalogue_in_same_chat(self):
        from app.database.connection import get_database, get_client
        db = get_database()
        self.addCleanup(get_client.cache_clear)
        self.addCleanup(db.client.close)
        products = list(db.products.find())
        categories = {p["category"] for p in products}
        cid = None
        for query in ("what categories do we have", "what products and categories do we sell"):
            with patch("app.services.conversation_service.understand", side_effect=AssertionError), \
                 patch("app.services.conversation_service.remember") as remember, \
                 patch("app.agents.selection.structured_model", side_effect=AssertionError):
                response = chat(ChatInput(message=query, conversation_id=cid))
                result = await orchestrate(remember.call_args.args[0], lambda *a, **kw: None)
            self.assertEqual(result["status"], "completed", result["errors"])
            report, = [f["report"] for t in result["task_results"].values() for f in t.get("findings", [])]
            rows = report["rows"]
            self.assertEqual({r["category"] for r in rows}, categories)
            self.assertTrue(all(c in result["final_response"] for c in categories))
            if cid:
                self.assertCountEqual([(r["product"], r["category"]) for r in rows],
                                      [(p["name"], p["category"]) for p in products])
            else:
                self.assertEqual(len(rows), len(categories))
            cid = response.conversation_id
