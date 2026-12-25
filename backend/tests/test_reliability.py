import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from pydantic import ValidationError

from app.agents.registry import registry
from app.agents.planning_agent import propose
from app.agents.insights import analyze
from app.schemas.business_request import BusinessRequest
from app.schemas.insights import SharedInput
from app.services.request_contract import RequestParser, constrain
from app.services.llm_service import InvalidChoice, ProviderFailure, understand
from scripts.evaluate_live import CASES, evaluate


def output(**changes):
    data = dict(intent="analysis", objective=CASES[0][0], departments=["sales", "sales"],
                products=[], categories=[], metrics=["sales_growth"], start_date=None, end_date=None,
                clarification_question=None, conditions=[
                    dict(metric="sales_growth_pct", operator=">", value=0),
                    dict(metric="current_stock", operator="lte", reference_metric="reorder_level")])
    data.update(changes)
    return SimpleNamespace(content=json.dumps(data), usage_metadata={"total_tokens": 42})


@patch("app.services.llm_service.config.GROQ_API_KEY", "offline")
class Reliability(IsolatedAsyncioTestCase):
    async def test_procurement_factors_are_not_rankings(self):
        text = "Which items should receive procurement attention based on supplier lead times, inventory and sales?"
        ranks = [dict(entity="product", metric=metric, limit=5, direction="descending")
                 for metric in ("units_sold", "revenue")]
        for rankings, question in [(ranks, None), ([], "What thresholds should I apply?")]:
            raw = output(intent="recommendation", objective=text, departments=["sales","inventory"],
                         metrics=["current_stock","lead_time_days","units_sold"], conditions=[],
                         rankings=rankings, clarification_question=question)
            req = RequestParser(text).parse(raw.content)
            self.assertFalse(req.rankings)
            self.assertIsNone(req.clarification_question)
            plan = await propose(req, registry.discover(req.departments))
            self.assertEqual({t.capability for t in plan.tasks},
                             {"get_stock_levels","get_sales_history","get_supplier_details","get_incoming_stock"})
        raw = output(intent="recommendation", objective=text, conditions=[], rankings=ranks[:1])
        for prefix in ["Rank the top five products. ", "Only include low stock. "]:
            self.assertTrue(RequestParser(prefix+text).parse(raw.content).rankings)
        write = output(intent="write", objective=text, conditions=[], rankings=[])
        self.assertEqual(RequestParser(text).parse(write.content).intent,"write")

    async def test_conditional_advice_without_requested_ranking(self):
        text = "Recommend products for a clearance sale based on declining demand and excess inventory over the last 120 days."
        raw = output(intent="recommendation", objective="Rank products for clearance",
                     departments=["sales", "inventory"], metrics=["sales_growth", "current_stock"],
                     conditions=[dict(metric="sales_growth", operator="lt", value=0),
                                 dict(metric="current_stock", operator="gt", reference_metric="max_stock_level")],
                     rankings=[dict(entity="product", metric="units_sold", direction="ascending", limit=5)])
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.return_value = raw
            req = understand(text, [])
        self.assertFalse(req.rankings)
        self.assertFalse(req.clarification_question)
        self.assertEqual(len(req.conditions), 2)
        self.assertEqual(req.start_date, "2026-08-03")
        self.assertTrue(req.monthly)
        plan = await propose(req, registry.discover(req.departments))
        self.assertEqual({t.capability for t in plan.tasks}, {"get_stock_levels", "get_sales_history"})
        for prefix in ("Recommend three", "Recommend the top", "Rank and recommend"):
            other = RequestParser(text.replace("Recommend", prefix)).parse(raw.content)
            self.assertTrue(other.rankings)
        self.assertTrue(RequestParser(text, [("human", "Show five items")]).parse(raw.content).rankings)

    async def test_sales_requested_but_missing_from_model_objective(self):
        from app.agents.response import summarize
        raw = output(objective="Find products below safety stock", departments=["inventory"],
                     metrics=["current_stock"], conditions=[dict(metric="current_stock", operator="lt",
                                                                 reference_metric="safety_stock")])
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.return_value = raw
            req = understand("Find products below safety stock and show their sales over the last 60 days.", [])
            plain = understand("Find products below safety stock.", [])
        self.assertEqual(plain.departments, ["inventory"])
        self.assertEqual((req.start_date, req.end_date), ("2026-10-02", "2026-11-30"))
        plan = await propose(req, registry.discover(req.departments))
        tools = {t.task_id:t.capability for t in plan.tasks}
        rows = {"get_stock_levels": [dict(product_id=k, product=k, stock=n, safety=3, reorder=10, maximum=50)
                                     for k,n in [("A",2),("B",3)]],
                "get_sales_history": [dict(product_id=k, product=k, units=n, revenue=n*10)
                                      for k,n in [("B",99),("A",52)]]}
        result = await analyze(req, SharedInput(instruction="screen", tools=tools,
            upstream={tid:dict(scope="test", rows=rows[name]) for tid,name in tools.items()}), None)
        answer = summarize(result)
        self.assertIn("52 units sold", answer)
        self.assertIn("₹520", answer)
        self.assertIn("safety stock 3", answer)
        self.assertNotIn("99 units sold", answer)

    async def test_rank_inventory_subset(self):
        for subset, operator, ref, metric, capability in [
            ("overstocked", "gt", "max_stock_level", "revenue", "get_overstocked_products"),
            ("low-stock", "lte", "reorder_level", "profit", "get_low_stock_products"),
        ]:
            message = f"Which of our currently {subset} products generated the least {metric}?"
            condition = dict(metric="current_stock", operator=operator, reference_metric=ref, value=None)
            data = dict(intent="report", objective=message, departments=["inventory", "sales"],
                        metrics=[metric], rankings=[dict(entity="product", metric=metric,
                                                         direction="ascending", limit=1)])
            req = RequestParser(message).parse(output(**data, conditions=[condition]).content)
            self.assertFalse(req.clarification_question)
            self.assertFalse(req.conditions)
            with patch("app.agents.selection.structured_model", side_effect=AssertionError):
                plan = await propose(req, registry.discover(req.departments))
            tasks = {t.capability: t for t in plan.tasks}
            source = tasks[capability]
            rank = tasks["get_top_selling_products"]
            self.assertIn(source.task_id, rank.depends_on)
            self.assertEqual(rank.input_mapping["products"].source_task, source.task_id)
            self.assertEqual(rank.input_mapping["products"].source_field, "product_ids")
            extra = dict(metric="revenue", operator="gt", value=100)
            mixed = RequestParser(message).parse(output(**data, conditions=[condition, extra]).content)
            self.assertFalse(mixed.clarification_question)
            self.assertEqual(len(mixed.conditions), 2)
            self.assertEqual([(s.kind,s.source) for s in mixed.operations],[("filter",0),("rank",1)])

    def test_rank_aliases_pass_provider_and_normalize(self):
        shape = BusinessRequest.model_json_schema()
        constrain(shape)
        allowed = shape["$defs"]["Ranking"]["properties"]["metric"]["enum"]
        for alias, canonical in [("gross_profit", "profit"), ("revenue_inr", "revenue"), ("units", "units_sold")]:
            self.assertIn(alias, allowed)
            raw = output(intent="report", metrics=[alias], conditions=[], rankings=[
                dict(entity="product", metric=alias, direction="descending", limit=3)])
            result = RequestParser().parse(raw.content)
            self.assertEqual(result.metrics, [canonical])
            self.assertEqual(result.rankings[0].metric, canonical)
        self.assertNotIn("gross_margin", allowed)

    async def test_outstanding_delivery_is_not_low_stock(self):
        from app.agents.inventory_agent import inventory_agent
        from app.agents.selection import choose
        raw = output(departments=["inventory"], metrics=["purchase_orders"],
                     conditions=[dict(metric="current_stock", operator="lte", reference_metric="reorder_level")])
        for message in ("Show me purchase orders that are still awaiting delivery.",
                        "List pending purchase orders", "Which POs are not yet received?"):
            result = RequestParser(message).parse(raw.content)
            self.assertEqual((result.intent, result.conditions), ("report", []))
            selected = await choose(inventory_agent, result)
            self.assertEqual([(c.name, route) for c, route in selected], [("get_incoming_stock", "direct")])
        for message in ("Show pending purchase orders for low stock products", "Show purchase orders"):
            self.assertTrue(RequestParser(message).parse(raw.content).conditions)
        self.assertTrue(RequestParser("List pending purchase orders", [("human", "Low stock")]).parse(raw.content).conditions)

    def test_brand_comparison_previous_quarter(self):
        raw = output(products=["Apple", "Samsung"], metrics=["brand_sales"],
                     conditions=[dict(metric="units_sold", operator="eq", value=None)])
        message = "Compare sales of Apple and Samsung during the previous quarter."
        result = RequestParser(message).parse(raw.content)
        self.assertEqual((result.intent, result.conditions), ("report", []))
        self.assertEqual((result.start_date, result.end_date), ("2026-07-01", "2026-09-30"))
        with self.assertRaisesRegex(InvalidChoice, "units_sold gt 20"):
            RequestParser(message + " Only include units sold above 20.").parse(raw.content)

    def test_quarter_does_not_override_other_periods(self):
        raw = output(conditions=[], metrics=["revenue"])
        for message in ("Compare last quarter with this quarter", "Revenue since last quarter"):
            self.assertIsNone(RequestParser(message).parse(raw.content).start_date)

    def test_explicit_thresholds(self):
        for text, metric, op, value in [
            ("Gross profit margin below 15%", "gross_margin", "lt", 15),
            ("Sales growth at least 0.15 percent", "sales_growth", "gte", .15),
            ("Revenue no more than ₹1,25,000", "revenue", "lte", 125000),
            ("Revenue > INR 2.5 lakh", "revenue", "gt", 250000),
            ("Units sold exactly 3 dozen", "units_sold", "eq", 36),
            ("Revenue over 90 days", "revenue", "lte", .15),
        ]:
            raw = output(metrics=[metric], conditions=[dict(metric=metric, operator="lte", value=.15)])
            condition, = RequestParser(text).parse(raw.content).conditions
            self.assertEqual((condition.operator, condition.value), (op, value), text)

    def test_incompatible_threshold(self):
        raw = output(metrics=["revenue"], conditions=[dict(metric="revenue", operator="lt", value=5)])
        self.assertTrue(RequestParser("Revenue below 5%").parse(raw.content).clarification_question)

    def test_snapshot_month_before_validation(self):
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.return_value = output(
                objective="List customers from Maharashtra", intent="report", region="Maharashtra",
                metrics=["customer_orders"], conditions=[], start_date="2025-10-01", end_date="2025-10-31")
            req = understand("Which customers from Maharashtra placed orders in October?", [])
            self.assertEqual((req.start_date,req.end_date), ("2026-10-01","2026-10-31"))
            self.assertEqual(req.region,"Maharashtra")
            self.assertFalse(req.clarification_question)
            chain.return_value.invoke.assert_called_once()

    def test_grounded_customer_report(self):
        text = "Which customers from Maharashtra placed orders in October?"
        bad = output(objective="customers", departments=["sales"], metrics=["customer_orders"],
                     region="Maharashtra", start_date="2025-10-01", end_date="2025-10-31",
                     conditions=[dict(metric="sales_growth",operator="gt",value=0)])
        fixed = RequestParser(text).parse(bad.content)
        self.assertEqual((fixed.intent, fixed.conditions, fixed.monthly), ("report", [], False))
        self.assertTrue(RequestParser("Which customers had rising sales in October?").parse(bad.content).conditions)
        self.assertTrue(RequestParser(text, [("human", "Find growing sales")]).parse(bad.content).conditions)

    def test_month_boundaries(self):
        from app.services.request_contract import resolve_month
        for text, expected in [("Sales in December",("2025-12-01","2025-12-31")),
                               ("Use February instead",("2026-02-01","2026-02-28")),
                               ("August 2026",("2026-08-01","2026-08-31"))]:
            data = dict(intent="report")
            resolve_month(text,data)
            self.assertEqual((data["start_date"],data["end_date"]),expected)
        explicit = dict(intent="report")
        resolve_month("Orders in October 2025",explicit)
        self.assertTrue(explicit["clarification_question"])
        for message in ("Orders before October","Compare October and November","Sales in October 12",
                        "October 3rd","Sales for the first week of October","May I see sales?",
                        "Sales from September 5 to October 9","Sales since October"):
            data = dict(intent="report")
            resolve_month(message,data)
            self.assertNotIn("start_date",data,message)

    def test_snapshot_month_spans(self):
        from app.services.request_contract import resolve_month
        for text, start, end in [
            ("Revenue in September and October combined", "2026-09-01", "2026-10-31"),
            ("From October to November", "2026-10-01", "2026-11-30"),
            ("December through February", "2025-12-01", "2026-02-28"),
            ("Total sales for Feb, Mar and Apr 2026", "2026-02-01", "2026-04-30"),
            ("Revenue between March 2026 and July 2026", "2026-03-01", "2026-07-31")]:
            data = dict(intent="report")
            resolve_month(text,data)
            self.assertEqual((data["start_date"],data["end_date"]),(start,end),text)
        for text in ("January and March combined", "September and October 2025 combined",
                     "Sales from March to January"):
            data = dict(intent="report")
            resolve_month(text,data)
            self.assertTrue(data["clarification_question"],text)

    def test_combined_ranking_no_retry(self):
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.return_value = output(
                intent="report",objective="sales", departments=["sales"],metrics=["revenue"],conditions=[],
                monthly=True, start_date="2025-09-01", end_date="2025-10-31",
                rankings=[dict(entity="product",metric="revenue",direction="descending",limit=5)])
            req = understand("Find the five products that generated the highest revenue during September and October combined.",[])
            self.assertEqual((req.start_date,req.end_date),("2026-09-01","2026-10-31"))
            self.assertFalse(req.monthly)
            self.assertEqual(req.ranking_for("product").limit,5)
            chain.return_value.invoke.assert_called_once()

    async def test_reconcile_group_comparisons(self):
        examples = [
            ("Which category generated the highest gross profit despite having the lowest sales volume?",
             "get_category_sales", {"profit","units_sold"}),
            ("Which region had the fewest units sold and maximum revenue in October?",
             "get_regional_sales", {"units_sold","revenue"}),
            ("Compare the lowest revenue and highest gross profit by category",
             "get_category_sales", {"profit","revenue"}),
        ]
        for message, tool, measures in examples:
            raw = output(intent="report", departments=["sales"], conditions=[], objective="report for facts and lists",
                         rankings=[dict(entity="category", metric="revenue", direction="ascending", limit=1),
                                   dict(entity="product", metric="units_sold", direction="descending", limit=5)])
            req = RequestParser(message).parse(raw.content)
            self.assertEqual(req.objective, message)
            self.assertFalse(req.rankings)
            self.assertEqual(set(req.metrics), measures)
            with patch("app.agents.selection.structured_model", side_effect=AssertionError):
                plan = await propose(req, registry.discover(req.departments))
            self.assertEqual([t.capability for t in plan.tasks], [tool])
            if "October" in message:
                self.assertEqual(req.start_date,"2026-10-01")

    def test_comparison_scope_guards(self):
        from app.agents.semantics import ground_extremes
        for text in ("Highest revenue product within the category with lowest profit",
                     "Which category has the highest revenue in each region and lowest profit?",
                     "Show the top five categories by highest revenue and lowest profit",
                     "Which region has highest profit margin and lowest revenue?"):
            data = dict(intent="report",departments=["sales"])
            ground_extremes(text,data)
            self.assertNotIn("rankings",data)
        data = dict(intent="write",departments=["sales"])
        ground_extremes("Which category has highest profit and lowest units?",data)
        self.assertEqual(data["intent"],"write")

    def test_schema(self):
        shape = BusinessRequest.model_json_schema()
        constrain(shape)
        self.assertFalse({"operations","workflow_hint","requires_dependency_planning","population"}
                         .intersection(shape["properties"]))
        self.assertNotIn("OperationStep",shape["$defs"])
        self.assertIn("totals_by",shape["properties"])
        self.assertNotIn("filters", shape["properties"])
        self.assertNotIn("DepartmentFilter", shape["$defs"])
        rank = shape["$defs"]["Ranking"]["properties"]
        self.assertEqual(set(rank["entity"]["enum"]), set(registry.rankers()))
        self.assertIn("revenue", rank["metric"]["enum"])
        self.assertIn("region", rank["per"]["anyOf"][0]["enum"])
        self.assertEqual(set(shape["$defs"]["Condition"]["properties"]["metric"]["enum"]), set(registry.measures()))

    def test_invalid(self):
        for conditions in [
            [dict(metric="sales_growth", operator="gt", reference_metric="current_stock")],
            [dict(metric="current_stock", operator="gt", value=4), dict(metric="current_stock", operator="lte", value=4)],
            [dict(metric="current_stock", operator="lt", reference_metric="reorder_level"),
             dict(metric="reorder_level", operator="lte", reference_metric="current_stock")],
            [dict(metric="unknown", operator="lt", value=4)],
            [dict(metric="current_stock", operator="lt", value=True)],
        ]:
            with self.assertRaises(ValidationError):
                RequestParser().parse(output(conditions=conditions).content)

    def test_retry_guard(self):
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.side_effect = [output(departments=["bad"]), output(products=["changed"])]
            result = understand("filter products", [])
            self.assertEqual(result.products, [])
            self.assertIn("sales", result.departments)
            self.assertEqual(chain.return_value.invoke.call_count, 2)
            hint = chain.return_value.invoke.call_args.args[0]["correction"][-1][1]
            self.assertIn("Allowed departments", hint)

    def test_partial_screen_clarifies(self):
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.return_value = output(conditions=[dict(metric="sales_growth", operator="gt", value=0)])
            self.assertTrue(understand(CASES[0][0], []).clarification_question)

    def test_duplicate_and_write(self):
        same = dict(metric="current_stock", operator="gt", value=3)
        request = RequestParser().parse(output(conditions=[same, same]).content)
        self.assertEqual(len(request.conditions), 1)
        with self.assertRaises(ValidationError):
            RequestParser().parse(output(intent="write").content)

    async def test_margin_uses_unrounded_value(self):
        req = RequestParser().parse(output(objective="Screen gross margins", metrics=["gross_margin"],
            conditions=[dict(metric="gross_margin", operator="lt", value=20)]).content)
        rows = [dict(product_id=p, revenue=100000, profit=n, units=1) for p,n in [("A",19999), ("B",20000)]]
        payload = SharedInput(instruction="screen", tools={"T1":"get_sales_history"},
                              upstream={"T1":dict(scope="sales", rows=rows)})
        result = await analyze(req, payload, None)
        self.assertEqual([f.product_id for f in result.findings], ["A"])

    def test_budget(self):
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.side_effect = [output(departments=["bad"]), output(), output(departments=["bad"])]
            report = evaluate(3)
            self.assertEqual(chain.return_value.invoke.call_count, 3)
            self.assertEqual(report["retry_success_pct"], 100)
            self.assertEqual(report["semantic_accuracy_pct"], 50)
            self.assertEqual(report["avg_tokens_per_call"], 42)
            self.assertEqual(report["failures_by_field"], {"departments": 2})
            self.assertEqual(report["first_pass_correct_pct"],0)
            self.assertEqual([(x["case"],x["outcome"]) for x in report["results"]],
                             [(1,"pass"),(2,"http_502")])

    async def test_parallel_screen(self):
        with patch("app.services.llm_service.build_chain") as chain:
            chain.return_value.invoke.return_value = output()
            req = understand(CASES[0][0], [])
            self.assertTrue(CASES[0][1](req))
            self.assertEqual(req.departments, ["sales", "inventory"])
            plan = await propose(req, registry.discover(req.departments))
            self.assertEqual([t.capability for t in plan.tasks], ["get_sales_history", "get_stock_levels"])
            self.assertFalse(any(t.depends_on for t in plan.tasks))
            chain.return_value.invoke.assert_called_once()
        sales = [dict(product_id=p, units=n, month=m, revenue=1)
                 for p in "ABC" for m, n in [("2026-09", 4), ("2026-11", 5)]]
        stocks = [dict(product_id=p, stock=n, reorder=4, maximum=20) for p,n in [("B", 5), ("A", 4)]]
        payload = SharedInput(instruction="screen", tools={t.task_id:t.capability for t in plan.tasks},
                              upstream={"T1":dict(scope="sales", rows=sales), "T2":dict(scope="inventory", rows=stocks)})
        result = await analyze(req, payload, None)
        self.assertEqual([f.product_id for f in result.findings], ["A", "A"])
        self.assertTrue(any("missing comparison" in note for note in result.limitations))
