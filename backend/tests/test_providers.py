import json
import unittest
from unittest.mock import patch
from uuid import UUID

import httpx
from langchain_core.prompts import ChatPromptTemplate

from app.main import app
from app.agents.selection import Selection
from app.orchestration.events import lookup
from app.services import providers, llm_service as llm


def local_answer(**data):
    return httpx.Response(200, request=httpx.Request("POST", providers.LOCAL_API),
                          json={"message":{"content":json.dumps(data)}, "prompt_eval_count":34, "eval_count":22})


class Providers(unittest.IsolatedAsyncioTestCase):
    def test_selective_reasoning(self):
        with providers.using("ollama"), patch.object(llm.config, "OLLAMA_SELECTIVE_THINKING", True):
            for message, expected in [("Show stock levels", False),
                                      ("Top product in each region", True),
                                      ("Stock above 12 units and revenue below INR 50000", True)]:
                llm.build_chain().invoke(dict(message=message, history=[], departments="", start="", end=""))
                self.assertEqual(self.local.call_args.kwargs["json"]["think"], expected)

    def test_missing_threshold_retries_once(self):
        fixed = dict(self.data, conditions=[dict(metric="current_stock", operator="lt", value=10)])
        self.local.side_effect = [local_answer(**self.data), local_answer(**fixed)]
        with providers.using("ollama"):
            result = llm.understand("Stock at least 2 dozen", [])
        self.assertEqual(self.local.call_count, 2)
        self.assertIn("current_stock gte 24", self.local.call_args.kwargs["json"]["messages"][-1]["content"])
        self.assertEqual(result.conditions[0].value, 24)

    def test_ollama_repairs_only_failed_comparison(self):
        first = dict(self.data, products=["PRD007"],conditions=[
            dict(metric="current_stock",operator="lt",reference_metric=None,value=None)])
        second = dict(self.data, products=[],intent="write",order_quantity=12,write_action="purchase_order",
                      conditions=[dict(metric="units_sold",operator="gt",reference_metric="safety_stock")])
        self.local.side_effect = [local_answer(**first),local_answer(**second)]
        with providers.using("ollama"):
            result = llm.understand("Find inventory below safety stock",[])
        self.assertEqual(self.local.call_count,2)
        self.assertEqual(result.products,["PRD007"])
        self.assertEqual(result.intent,"analysis")
        self.assertIsNone(result.write_action)
        self.assertIsNone(result.order_quantity)
        condition, = result.conditions
        self.assertEqual((condition.metric,condition.operator,condition.reference_metric),
                         ("current_stock","lt","safety_stock"))

    def setUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        llm.build_chain.cache_clear()
        self.addCleanup(llm.build_chain.cache_clear)
        self.enterContext(patch.object(llm.config, "GROQ_API_KEY", ""))
        self.groq = self.enterContext(patch.object(llm, "ChatGroq", side_effect=AssertionError("Cloud call")))
        self.local = self.enterContext(patch.object(httpx, "post"))
        self.data = dict(intent="report", objective="Show stock levels", departments=["inventory"],
                         metrics=["current_stock"], products=[], categories=[], start_date=None,
                         end_date=None, clarification_question=None)
        self.local.return_value = local_answer(**self.data)

    async def send(self, provider="ollama", **kwargs):
        return await self.client.post("/chat", json=dict(provider=provider, message="Show stock levels", **kwargs))

    async def test_local_workflow(self):
        with patch.object(llm.quota,"call",side_effect=AssertionError("Groq quota")):
            response = await self.send()
            self.assertEqual(response.status_code,200,response.text)
            result = response.json()
            self.assertEqual(result["provider"],"ollama")
            job = lookup(UUID(result["workflow"]["workflow_id"]))
            self.assertEqual(job.state.provider,"ollama")
            self.assertEqual(providers.active.get(),"groq")
            self.assertEqual(self.local.call_args.args,(providers.LOCAL_API,))
            opts = self.local.call_args.kwargs
            self.assertFalse(opts["trust_env"])
            self.assertNotIn("headers",opts)
            self.assertIn("conditions",opts["json"]["format"]["required"])
            self.local.return_value = local_answer(tools=["get_stock_levels"])

            async def run(*args):
                self.assertEqual(providers.active.get(),"ollama")
                chain = ChatPromptTemplate.from_messages([("human","{input}")]) | llm.structured_model(Selection,"tools")
                answer = await llm.validated_call(chain, dict(input="Stock"), Selection.model_validate_json)
                self.assertEqual(answer.tools,["get_stock_levels"])
                return {"status":"completed"}

            with patch("app.orchestration.events.orchestrate", side_effect=run):
                await job.run()
            self.assertEqual(job.state.status,"completed",job.state.errors)
            self.assertEqual(providers.active.get(),"groq")

    async def test_isolated_history(self):
        original = (await self.send()).json()
        cid = original["conversation_id"]
        self.assertEqual((await self.send("groq",conversation_id=cid)).status_code,409)
        self.local.return_value = local_answer(action="update", objective="Show stock levels", changes=[])
        self.assertEqual((await self.send(conversation_id=cid)).status_code,200)
        self.assertEqual([m["role"] for m in self.local.call_args.kwargs["json"]["messages"]],
                         ["system","user","assistant","user"])
        self.groq.assert_not_called()

    async def test_unavailable_does_not_fall_back(self):
        self.local.side_effect = httpx.ConnectError("offline")
        r = await self.send()
        self.assertEqual(r.status_code,503)
        self.assertIn("Ollama",r.text)
        self.groq.assert_not_called()
        self.assertEqual((await self.send("other")).status_code,422)
        self.assertEqual((await self.send("groq")).status_code,503)

    async def test_local_retry_and_write_gate(self):
        first = self.data | dict(intent="write", departments=["unknown"])
        self.local.side_effect = [local_answer(**first),local_answer(**(first | dict(departments=["inventory"])))]
        r = await self.send()
        self.assertTrue(r.json()["requires_approval"])
        self.assertEqual(self.local.call_count,2)
        self.groq.assert_not_called()

    async def test_cache_isolation(self):
        with providers.using("ollama"):
            local = llm.build_chain()
        with self.assertRaisesRegex(AssertionError,"Cloud call"):
            llm.build_chain()
        with providers.using("ollama"):
            self.assertIs(local,llm.build_chain())
