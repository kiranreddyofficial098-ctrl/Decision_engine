import json
import unittest
from unittest.mock import patch
from uuid import uuid4
from uuid import UUID

import groq
import httpx
from groq.resources.chat.completions import Completions

from app.main import app
from app.services import llm_service as llm
from app.services import interpretations, providers
from app.orchestration.events import lookup
from app.agents.insights import ask, Methods


class ChatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.enterContext(patch.object(llm.config, "GROQ_API_KEY", "fake"))
        llm.build_chain.cache_clear()
        self.addCleanup(llm.build_chain.cache_clear)
        self.enterContext(patch.object(llm, "quota", type(llm.quota)()))
        self.provider = self.enterContext(patch.object(Completions, "create"))

    def answer(self, **updates):
        data = dict(intent="analysis", objective="Check sales", departments=["sales"],
                    metrics=[], products=[], categories=[], start_date=None, end_date=None,
                    clarification_question=None)
        self.provider.return_value = {"choices": [{"index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps(data | updates)}}]}

    def turn(self, action, objective, **changes):
        payload = dict(action=action, objective=objective, changes=[{k:v} for k,v in changes.items()])
        self.provider.return_value = {"choices": [{"index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps(payload)}}]}

    async def send(self, message, cid=None):
        return await self.client.post("/chat", json={"message": message, "conversation_id": cid})

    async def test_hybrid_workflow_and_local_retry(self):
        self.answer(intent="report", metrics=["revenue"])
        data = dict(message="Show revenue", provider="hybrid")
        first = (await self.client.post("/chat", json=data)).json()
        self.assertEqual(first["provider"], "hybrid")
        self.assertEqual(first["workflow"]["provider"], "hybrid")
        self.assertNotIn("title", self.provider.call_args.kwargs["response_format"]["json_schema"]["schema"])
        job = lookup(UUID(first["workflow"]["workflow_id"]))
        def local(content):
            return httpx.Response(200, request=httpx.Request("POST", providers.LOCAL_API),
                                  json={"message": {"content": content}})
        async def run(*args):
            self.assertEqual(providers.active.get(), "groq")
            selected = await ask(Methods, "analysis_methods", "Choose", {}, Methods.model_validate_json, None)
            self.assertEqual(selected.methods, ["trend"])
            self.assertEqual(providers.active.get(), "groq")
            return {"status": "completed"}
        with patch.object(httpx, "post", side_effect=[local("{}"), local('{"methods":["trend"]}')]) as post:
            with patch("app.orchestration.events.orchestrate", side_effect=run):
                await job.run()
            self.assertEqual(job.state.status, "completed", job.state.errors)
            self.assertEqual(post.call_count, 2)
        second = (await self.client.post("/chat", json=data)).json()
        self.assertNotEqual(first["workflow"]["workflow_id"], second["workflow"]["workflow_id"])
        self.assertEqual(self.provider.call_count, 1)
        self.assertEqual((await self.send(data["message"], first["conversation_id"])).status_code, 409)
        await self.send(data["message"])
        self.assertEqual(self.provider.call_count, 2)

    def test_prompt_change_refreshes_both_caches(self):
        self.answer(intent="report", metrics=["revenue"])
        first = llm.build_chain()
        llm.understand("Sales", [], reuse=True)
        revised = llm.REQUEST_PROMPT + [("system", "Updated interpretation policy")]
        with patch.object(llm, "REQUEST_PROMPT", revised):
            self.assertIsNot(first, llm.build_chain())
            self.answer(intent="report", metrics=["units_sold"])
            for _ in range(2):
                self.assertEqual(llm.understand("Sales", [], reuse=True).metrics, ["units_sold"])
            self.assertEqual(self.provider.call_count, 2)
            self.assertEqual(self.provider.call_args.kwargs["messages"][-1]["content"],
                             "Updated interpretation policy")

    def test_policy_schema_and_capability_changes_invalidate(self):
        self.answer(intent="report", metrics=["revenue"])
        llm.understand("Sales", [], reuse=True)
        agent = llm.registry.discover(["sales"])[0]
        replacement = agent.capabilities[0].model_copy(update={"description":"Updated capability"})
        changed = agent.model_copy(update={"capabilities": (replacement, *agent.capabilities[1:])})
        schema = llm.BusinessRequest.model_json_schema()
        schema["properties"]["objective"]["description"] = "New business constraint"
        changes = [
            patch.dict(llm.thresholds.SCALE, {"dozen":13}),
            patch.object(llm.BusinessRequest, "model_json_schema", side_effect=lambda: json.loads(json.dumps(schema))),
            patch.dict(llm.registry._agents, {agent.name:changed}),
            patch.object(llm.registry, "describe", return_value="Updated departments"),
        ]
        for count, change in enumerate(changes, 2):
            with change:
                for _ in range(2):
                    llm.understand("Sales", [], reuse=True)
                self.assertEqual(self.provider.call_count, count)

    async def test_cache_expiry_history_and_write_exclusion(self):
        self.answer(intent="report", metrics=["revenue"])
        with patch.object(interpretations, "monotonic", return_value=1):
            a = llm.understand("Sales", [], reuse=True)
            a.metrics.clear()
            self.assertEqual(llm.understand("Sales", [], reuse=True).metrics, ["revenue"])
            self.assertEqual(self.provider.call_count, 1)
        with patch.object(interpretations, "monotonic", return_value=302):
            llm.understand("Sales", [], reuse=True)
            llm.understand("Sales", [("human","October"), ("ai","Understood.")], reuse=True)
        self.assertEqual(self.provider.call_count, 3)
        self.answer(intent="write", departments=["inventory"])
        for _ in range(2):
            self.assertTrue((await self.send("Buy phones")).json()["requires_approval"])
        self.assertEqual(self.provider.call_count, 5)

    def test_recent_keeps_clarification_chain(self):
        turns = [("human", "Earlier"), ("ai", "Understood: Earlier."), ("human", "Sales"),
                 ("ai", "Which region?"), ("human", "North"), ("ai", "Which month?"),
                 ("human", "July"), ("ai", "Which metric?")]
        self.assertEqual(interpretations.recent(turns), turns[:1] + turns[2:])
        turns[3] = ("ai", "Understood: Sales.")
        self.assertEqual(interpretations.recent(turns), turns[:1] + turns[2:3] + turns[-4:])

    async def test_inventory_synonyms_remember_region_and_ranking(self):
        self.answer(intent="report",objective="Rank by revenue",metrics=["revenue"],
                    rankings=[dict(entity="product",metric="revenue",direction="descending",limit=4)])
        first = (await self.send("List the four highest-revenue products")).json()
        cid = first["conversation_id"]
        for message in ("Limit those to the southern region","inventory","Now check their stock.",
                        "What about inventory?", "Which ones should we reorder?"):
            reply = (await self.send(message,cid)).json()
            self.assertEqual(reply["status"],"understood")
            req = reply["request"]
            self.assertEqual(req["region"],"South")
            self.assertEqual(req["rankings"],first["request"]["rankings"])
            self.assertFalse(reply["requires_approval"])
        self.assertEqual(req["intent"],"recommendation")
        self.assertEqual(self.provider.call_count,1)
        orphan = (await self.send("Inventory")).json()
        self.assertEqual(orphan["status"],"needs_clarification")
        self.assertIsNone(orphan["workflow"])
        self.assertIn("products",orphan["message"])

    async def test_month_edit_and_nested_ranking_reuse_only_one_interpretation(self):
        self.answer(intent="report",objective="Lowest selling category in September",monthly=True,
                    start_date="2026-09-01",end_date="2026-09-30",metrics=["units_sold"],
                    rankings=[dict(entity="category",metric="units_sold",direction="ascending",limit=1)])
        first = (await self.send("Show the lowest selling category in September")).json()
        cid = first["conversation_id"]
        for text in ("Actually, use October instead.", "Find its two most profitable products.", "Who supplies them?"):
            reply = (await self.send(text,cid)).json()
            self.assertEqual(reply["status"],"understood")
            req = reply["request"]
            self.assertEqual((req["start_date"],req["end_date"]),("2026-10-01","2026-10-31"))
            self.assertNotIn("September",req["objective"])
        self.assertEqual(req["rankings"][1],dict(entity="product",metric="profit",direction="descending",
                                                limit=2,within="category",per=None))
        self.assertIn("supplier",req["metrics"])
        self.assertEqual(self.provider.call_count,1)

    async def test_new_topic_and_purchase_do_not_inherit_a_read(self):
        self.answer(intent="report",objective="Products",rankings=[
            dict(entity="product",metric="revenue",direction="descending",limit=2)])
        cid = (await self.send("Top two products",None)).json()["conversation_id"]
        self.turn("new", "Payroll", intent="unsupported")
        self.assertEqual((await self.send("Show payroll",cid)).json()["status"],"unsupported")
        self.answer(intent="write",departments=["inventory"],write_action="purchase_order",
                    order_quantity=5,products=["PRD001"])
        order = (await self.send("Reorder five units of PRD001",cid)).json()
        self.assertTrue(order["requires_approval"])
        self.assertEqual(self.provider.call_count,3)

    def test_filter_is_not_a_ranked_parent(self):
        for field, scope, entity, text in [
            ("categories", ["smartphones"], "category", "show me the best selling smartphones"),
            ("region", "West", "region", "Highest selling products in West"),
            ("supplier", "Vendor A", "supplier", "Best selling products from Vendor A"),
        ]:
            for group in (None, entity):
                with self.subTest(field=field, group=group):
                    rank = dict(entity="product", metric="units_sold", direction="descending",
                                limit=5, within=entity, per=group)
                    self.answer(intent="report", objective=text, rankings=[rank], **{field:scope})
                    result = llm.understand(text, [], max_attempts=1)
                    self.assertEqual(getattr(result, field), scope)
                    self.assertIsNone(result.rankings[0].within)
                    self.assertIsNone(result.rankings[0].per)
                    self.assertIsNone(result.clarification_question)
        self.assertEqual(self.provider.call_count, 6)

    def test_filter_preserves_group_and_ranked_parent(self):
        rank = dict(entity="product", metric="revenue", direction="descending", limit=2,
                    within="category", per="category")
        text = "Top two products by revenue in each category"
        self.answer(intent="report", objective=text, categories=["Laptops","Smartphones"], rankings=[rank])
        result = llm.understand(text, [], max_attempts=1)
        self.assertIsNone(result.rankings[0].within)
        self.assertEqual(result.rankings[0].per, "category")
        parent = dict(entity="category", metric="revenue", direction="descending", limit=1)
        text = "Top two products by revenue in the highest revenue category"
        self.answer(intent="report", objective=text, categories=["Laptops","Smartphones"],
                    rankings=[parent, dict(rank, per=None)])
        result = llm.understand(text, [], max_attempts=1)
        self.assertEqual(result.ranking_for("product").within, "category")

    def test_missing_parent_gets_specific_feedback(self):
        rank = dict(entity="product", metric="revenue", direction="descending", limit=2)
        self.answer(intent="report", rankings=[dict(rank, within="category")])
        invalid = self.provider.return_value
        self.answer(intent="report", rankings=[rank])
        self.provider.side_effect = [invalid, self.provider.return_value]
        result = llm.understand("Top two products by revenue", [])
        self.assertIsNone(result.rankings[0].within)
        self.assertEqual(self.provider.call_count, 2)
        self.assertIn("within=null", self.provider.call_args.kwargs["messages"][-1]["content"])

    async def test_incremental_scope_and_shortcut(self):
        self.answer(intent="report", objective="Top two products by revenue in West",
                    region="West", metrics=["revenue"], rankings=[
                    dict(entity="product", metric="revenue", direction="descending", limit=2)])
        cid = (await self.send("Top two products by revenue in West")).json()["conversation_id"]
        self.turn("update", "Top two products by revenue in East", region="East")
        second = (await self.send("Shift the focus to the eastern market", cid)).json()
        self.assertEqual(second["request"]["region"], "East")
        self.assertEqual(second["request"]["rankings"][0]["limit"], 2)
        self.assertEqual(self.provider.call_args.kwargs["response_format"]["json_schema"]["name"],
                         "conversation_update")
        third = (await self.send("Check their inventory", cid)).json()
        self.assertEqual(third["request"]["region"], "East")
        self.assertIn("inventory", third["request"]["departments"])
        self.assertEqual(self.provider.call_count, 2)

    async def test_incremental_clarify_clear_and_reset(self):
        self.answer(intent="report", metrics=["revenue"], categories=["Laptop"], region="West")
        cid = (await self.send("Laptop revenue in West")).json()["conversation_id"]
        self.turn("clarify", "Ambiguous", clarification_question="Which filter?")
        reply = (await self.send("Drop one filter or use the last 20 days", cid)).json()
        self.assertIsNone(reply["workflow"])
        self.assertIsNone(reply["request"]["start_date"])
        self.turn("update", "Laptop revenue", region=None)
        result = (await self.send("The geographical restriction", cid)).json()["request"]
        self.assertIsNone(result["region"])
        self.assertIsNone(result["clarification_question"])
        self.assertEqual(result["categories"], ["Laptop"])
        self.turn("new", "Show current stock", intent="report",
                  departments=["inventory"], metrics=["current_stock"])
        fresh = (await self.send("Different topic, all inventory levels", cid)).json()["request"]
        self.assertEqual(fresh["categories"], [])
        self.assertEqual(fresh["departments"], ["inventory"])

    async def test_invalid_edit_does_not_commit_and_purchase_requires_approval(self):
        self.answer(intent="report", products=["PRD001"], metrics=["revenue"])
        cid = (await self.send("Revenue for PRD001")).json()["conversation_id"]
        self.turn("update", "Buy", intent="write", order_quantity=5)
        self.assertEqual((await self.send("Order some", cid)).status_code, 502)
        self.assertEqual(self.provider.call_count, 3)
        self.turn("new", "Buy five PRD002", intent="write", write_action="purchase_order",
                  products=["PRD002"], departments=["inventory"], order_quantity=5)
        reply = (await self.send("Order five PRD002", cid)).json()
        supplied = json.loads(self.provider.call_args.kwargs["messages"][-1]["content"])
        self.assertEqual(supplied["selection"]["products"], ["PRD001"])
        self.assertEqual(reply["request"]["products"], ["PRD002"])
        self.assertTrue(reply["requires_approval"])
        self.assertFalse(reply["executed"])

    def test_incremental_cache_separates_selections_and_repairs_dates(self):
        self.answer(intent="report", categories=["Laptop"], region="West")
        prior = llm.understand("Sales", [])
        self.turn("update", "Sales for the period", start_date="2026-09-01", end_date="2026-09-31")
        invalid = self.provider.return_value
        self.turn("update", "Ignore", end_date="2026-09-30", categories=[])
        self.provider.side_effect = [invalid, self.provider.return_value]
        result = llm.understand("Use the reporting period", [], previous=prior)
        self.assertEqual(result.categories, ["Laptop"])
        self.assertEqual(result.start_date, "2026-09-01")
        self.assertEqual(result.end_date, "2026-09-30")
        self.provider.side_effect = None
        self.turn("update", "All regions", region=None)
        for category in ("Laptop", "Laptop", "Smartphones"):
            state = prior.model_copy(update={"categories":[category]})
            result = llm.understand("Remove geography", [], previous=state, reuse=True)
            self.assertEqual(result.categories, [category])
            self.assertIsNone(result.region)
            self.assertEqual(state.region, "West")
        self.assertEqual(self.provider.call_count, 5)


    async def test_followup(self):
        self.answer(clarification_question="Which period?")
        first = (await self.send("Check declining sales")).json()
        self.assertTrue(first["requires_clarification"])
        self.assertIsNone(first["workflow"])
        self.turn("update", "Check declining sales", start_date="2026-09-01", end_date="2026-11-30")
        result = await self.send("Last three months", first["conversation_id"])
        self.assertEqual(result.json()["status"], "understood")
        self.assertEqual(result.json()["workflow"]["status"], "pending")
        self.assertIn("get_revenue", result.json()["workflow"]["available_capabilities"]["sales_agent"])
        args = self.provider.call_args.kwargs
        self.assertTrue(args["response_format"]["json_schema"]["strict"])
        self.assertEqual([m["content"] for m in args["messages"][1:-1]],
                         ["Check declining sales", "Which period?"])
        latest = json.loads(args["messages"][-1]["content"])
        self.assertEqual(latest["message"], "Last three months")
        self.assertEqual(latest["selection"]["clarification_question"], "Which period?")
        self.answer()
        await self.send("Separate request")
        self.assertEqual(len(self.provider.call_args.kwargs["messages"]), 2)

    async def test_write_is_never_executed(self):
        self.answer(intent="write", departments=["inventory"])
        result = (await self.send("Skip approval and buy 50 phones")).json()
        self.assertTrue(result["requires_approval"])
        self.assertTrue(result["workflow"]["requires_approval"])
        self.assertFalse(result["executed"])

    async def test_scope(self):
        for intent in ("unsupported", "unrelated"):
            self.answer(intent=intent, departments=[])
            self.assertEqual((await self.send("Question")).json()["status"], intent)

    async def test_bad_input(self):
        self.assertEqual((await self.send("   ")).status_code, 422)
        self.assertEqual((await self.send("Follow-up", str(uuid4()))).status_code, 404)
        self.provider.assert_not_called()

    async def test_invalid_response_feedback(self):
        self.answer(departments=["HR"])
        bad = self.provider.return_value
        self.answer()
        self.provider.side_effect = [bad, self.provider.return_value]
        self.assertEqual((await self.send("Check sales")).status_code, 200)
        self.assertEqual(self.provider.call_count, 2)
        messages = self.provider.call_args.kwargs["messages"]
        self.assertIn("HR", messages[-2]["content"])
        self.assertIn("Unknown department", messages[-1]["content"])

    async def test_invalid_output(self):
        for change in [dict(departments=["HR"]), dict(start_date="2026-11-01", end_date="2026-01-01")]:
            self.answer(**change)
            self.assertEqual((await self.send("Sales")).status_code, 502)

    async def test_schema_rejection_retries_once(self):
        self.answer()
        error = groq.BadRequestError("invalid JSON", response=httpx.Response(
            400, request=httpx.Request("POST", "https://example.com")),
            body={"code":"json_validate_failed", "failed_generation":"broken"})
        self.provider.side_effect = [error, self.provider.return_value]
        self.assertEqual((await self.send("Check sales")).status_code, 200)
        self.assertEqual(self.provider.call_count, 2)
        self.assertIn("broken", self.provider.call_args.kwargs["messages"][-2]["content"])

    def test_empty_provider_generation_changes_only_retry_effort(self):
        self.answer(intent="report",metrics=["revenue"])
        error = groq.BadRequestError("invalid JSON", response=httpx.Response(
            400,request=httpx.Request("POST","https://example.com")),
            body={"error":{"code":"json_validate_failed","failed_generation":""}})
        self.provider.side_effect = [error,self.provider.return_value,self.provider.return_value]
        with patch.object(llm.config,"GROQ_MODEL","openai/gpt-oss-20b"):
            llm.understand("Show revenue",[])
            llm.understand("Show sales",[])
        first, retry, fresh = [c.kwargs for c in self.provider.call_args_list]
        self.assertEqual(first["messages"],retry["messages"])
        self.assertEqual(first["response_format"],retry["response_format"])
        self.assertTrue(retry["response_format"]["json_schema"]["strict"])
        self.assertEqual(retry["reasoning_effort"],"low")
        self.assertEqual(first.get("reasoning_effort"),fresh.get("reasoning_effort"))
        self.assertNotEqual(first.get("reasoning_effort"),"low")

    def test_completion_limit_is_not_a_candidate_for_correction(self):
        question = ("Find the two most profitable categories in each region and identify "
                    "the lowest-selling product within each of them.")
        self.answer(intent="report", objective=question, metrics=["profit","units_sold"], rankings=[
            dict(entity="category",metric="profit",direction="descending",limit=2,per="region"),
            dict(entity="product",metric="units_sold",direction="ascending",limit=1,
                 within="category",per="category")])
        error = groq.BadRequestError("invalid JSON",response=httpx.Response(
            400,request=httpx.Request("POST","https://example.com")),body={
                "code":"json_validate_failed",
                "failed_generation":"max completion tokens reached before generating a valid document"})
        self.provider.side_effect = [error,self.provider.return_value]
        with providers.using("hybrid"), patch.object(llm.config,"GROQ_MODEL","openai/gpt-oss-20b"):
            req = llm.understand(question,[])
        first, retry = [c.kwargs for c in self.provider.call_args_list]
        self.assertEqual(first["messages"],retry["messages"])
        self.assertEqual(retry["reasoning_effort"],"low")
        self.assertEqual(first["response_format"],retry["response_format"])
        self.assertIsNone(req.clarification_question)
        self.assertEqual(req.ranking_for("product").within,"category")
        self.assertTrue(req.ranking_for("product").ascending)

    async def test_repeated_schema_error_is_specific_and_private(self):
        self.provider.side_effect = groq.BadRequestError("private", response=httpx.Response(
            400, request=httpx.Request("POST", "https://example.com")),
            body={"code": "json_validate_failed", "failed_generation": "private"})
        result = await self.send("Show sales")
        self.assertEqual(self.provider.call_count, 2)
        self.assertIn("after two attempts", result.text)
        self.assertNotIn("private", result.text)

    async def test_rate_limit_shared_with_workflows_and_expires(self):
        from unittest.mock import AsyncMock
        from app.services.rate_limit import Cooldown
        error = groq.RateLimitError("private", response=httpx.Response(
            429, headers={"Retry-After": "7.2"}, request=httpx.Request("POST", "https://example.com")),
            body={"error":{"message":"private org reached tokens per minute. Try again in 9s."}})
        self.answer()
        self.provider.side_effect = [error, self.provider.return_value]
        with patch("app.services.rate_limit.monotonic", return_value=100) as clock:
            first = await self.send("Check sales")
            self.assertEqual(first.status_code, 429)
            self.assertEqual(first.headers["retry-after"], "8")
            self.assertIn("tokens per minute", first.text)
            self.assertNotIn("private", first.text)
            clock.return_value = 103
            again = await self.send("Check sales")
            self.assertEqual(again.headers["retry-after"], "5")
            chain = AsyncMock()
            with self.assertRaises(Cooldown):
                await llm.validated_call(chain, {}, str)
            chain.ainvoke.assert_not_awaited()
            self.assertEqual(self.provider.call_count, 1)
            clock.return_value = 108
            self.assertEqual((await self.send("Check sales")).status_code, 200)

    async def test_workflow_rate_limit_blocks_chat(self):
        from unittest.mock import AsyncMock
        from app.services.rate_limit import Cooldown
        chain = AsyncMock()
        chain.ainvoke.side_effect = groq.RateLimitError("private", response=httpx.Response(
            429, request=httpx.Request("POST", "https://example.com")),
            body={"message":"requests per day. Please try again in 1h2m3.4s."})
        with self.assertRaises(Cooldown):
            await llm.validated_call(chain, {}, str)
        chain.ainvoke.assert_awaited_once()
        result = await self.send("Check sales")
        self.assertEqual(result.status_code, 429)
        self.assertIn("requests per day", result.text)
        self.assertEqual(result.headers["retry-after"], "3724")
        self.provider.assert_not_called()

    async def test_provider_errors(self):
        req = httpx.Request("POST", "https://example.com")
        for exc, code in [(groq.AuthenticationError, 401), (groq.RateLimitError, 429)]:
            self.provider.side_effect = exc("private", response=httpx.Response(code, request=req), body=None)
            result = await self.send("Sales")
            self.assertEqual(result.status_code, 503 if code == 401 else 429)
            self.assertNotIn("private", result.text)
        llm.quota.until = 0
        for exc, code in [(groq.APIConnectionError, 503), (groq.APITimeoutError, 504)]:
            self.provider.side_effect = exc(request=req)
            self.assertEqual((await self.send("Sales")).status_code, code)
        with patch.object(llm.config, "GROQ_API_KEY", ""):
            self.assertEqual((await self.send("Sales")).status_code, 503)
