import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID

import groq
import httpx
from groq.resources.chat.completions import Completions

from app.main import app
from app.orchestration.events import lookup
from app.services import diagnostics as diag, llm_service as llm


class Diagnostics(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.enterContext(patch.object(llm.config, "GROQ_API_KEY", "private-key"))
        self.enterContext(patch.object(llm, "quota", type(llm.quota)()))
        llm.build_chain.cache_clear()
        self.addCleanup(llm.build_chain.cache_clear)
        self.provider = self.enterContext(patch.object(Completions, "create"))
        self.records = []
        self.enterContext(patch.object(diag.logger, "info", side_effect=lambda line: self.records.append(json.loads(line))))

    def tearDown(self):
        self.assertNotIn("private", json.dumps(self.records))
        self.assertIsNone(diag.trace_id.get())

    def answer(self, **updates):
        data = dict(intent="analysis", objective="private objective", departments=["sales"],
                    metrics=[], products=[], categories=[], start_date=None, end_date=None,
                    clarification_question=None)
        return {"choices": [{"index": 0, "finish_reason": "stop",
                 "message": {"role": "assistant", "content": json.dumps(data | updates)}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 9, "total_tokens": 51}}

    async def send(self):
        return await self.client.post("/chat", json={"message": "private business question"})

    async def test_test_runner_uses_separate_sink(self):
        self.assertEqual(diag.LOG_PATH.name, "test-operations.jsonl")

    async def test_fields_usage_and_retry(self):
        self.provider.side_effect = [self.answer(intent="private", **{"private-field": "private"}),
                                     self.answer()]
        response = await self.send()
        self.assertEqual(response.status_code, 200)
        first, second = self.records
        self.assertEqual(first["source"], "python")
        self.assertEqual(first["issues"][0]["field"], "intent")
        self.assertEqual(first["tokens"], {"input":42, "output":9, "total":51})
        self.assertEqual(first["trace_id"], response.headers["X-Trace-ID"])
        self.assertEqual(first["call_id"], second["call_id"])
        self.assertTrue(first["retry"])
        self.assertEqual((second["attempt"], second["outcome"]), (2, "success"))

    async def test_model_rule_and_provider_rejection(self):
        self.provider.side_effect = [self.answer(departments=["private"]),
            groq.BadRequestError("private", response=httpx.Response(
                400, request=httpx.Request("POST", "https://example.com")),
                body={"error":{"code":"json_validate_failed","failed_generation":"private"}})]
        response = await self.send()
        first, last = self.records
        self.assertEqual(first["issues"], [{"field":"departments","code":"unknown_department"}])
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.headers["X-Trace-ID"], last["trace_id"])
        self.assertEqual(last["source"], "groq")
        self.assertEqual(last["provider_code"], "json_validate_failed")
        self.assertIsNone(last["tokens"]["total"])
        self.assertFalse(last["retry"])

    async def test_workflow_propagates_trace_to_parallel_calls(self):
        self.provider.return_value = self.answer()
        response = await self.send()
        job = lookup(UUID(response.json()["workflow"]["workflow_id"]))
        async def work(*args):
            async def select(dept):
                chain = AsyncMock()
                chain.ainvoke.return_value = SimpleNamespace(content="private",
                    response_metadata={"token_usage":{"prompt_tokens":3,"completion_tokens":5}})
                await llm.validated_call(chain, {"department":dept}, str, operation="department_tools")
            await asyncio.gather(select("sales"), select("inventory"))
            return {"status":"completed"}
        with patch("app.orchestration.events.orchestrate", work):
            job.start()
            await job.runner
        self.assertEqual({r["trace_id"] for r in self.records}, {response.headers["X-Trace-ID"]})
        self.assertEqual(len({r["call_id"] for r in self.records}), 3)
        self.assertEqual({r["department"] for r in self.records[1:]}, {"inventory","sales"})
        self.assertEqual(self.records[-1]["tokens"]["total"], 8)

    async def test_cooldown_does_not_count_as_another_call(self):
        self.provider.side_effect = groq.RateLimitError("private", response=httpx.Response(
            429, headers={"Retry-After":"30"}, request=httpx.Request("POST","https://example.com")), body={})
        await self.send()
        await self.send()
        first, second = self.records
        self.assertEqual(first["outcome"], "rate_limited")
        self.assertEqual(second["outcome"], "blocked")
        self.assertFalse(second["provider_called"])
        self.assertNotEqual(first["trace_id"], second["trace_id"])
        self.assertEqual(self.provider.call_count, 1)

    async def test_local_failure_is_not_retried(self):
        chain = AsyncMock()
        chain.ainvoke.return_value = SimpleNamespace(content="private")
        def fail(_):
            raise RuntimeError("private")
        with self.assertRaises(RuntimeError):
            await llm.validated_call(chain, {}, fail, operation="task_links")
        record, = self.records
        self.assertEqual(record["source"], "python")
        self.assertFalse(record["retry"])
