import os
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from langchain_core.runnables import RunnableLambda

from app.agents.insights import analyze, decide, validate_decision
from app.agents.explanations import explain, grounded_text, parse_insights
from app.services.providers import using
from app.orchestration.graph import initialize_workflow
from app.orchestration.orchestrator import orchestrate
from app.schemas.business_request import BusinessRequest
from app.schemas.insights import SharedInput
from app.services.llm_service import InvalidChoice
from app.tools.analysis import calculate


def request(**changes):
    data = dict(intent="recommendation", objective="Which products should we reorder?",
                departments=["sales", "inventory"], metrics=[], products=[], categories=[],
                start_date="2026-11-01", end_date="2026-11-30", clarification_question=None)
    return BusinessRequest(**(data | changes))


def evidence():
    tables = {
        "get_sales_history": [dict(units=90, revenue=1000, profit=250)],
        "get_stock_levels": [dict(stock=10, safety=8, reorder=15, maximum=60)],
        "get_supplier_details": [dict(lead_days=7)],
        "get_incoming_stock": [dict(expected="2026-12-07", units=5), dict(expected="2026-12-08", units=20)]
    }
    names = {f"T{i}": name for i, name in enumerate(tables, 1)}
    return SharedInput(instruction="Test", tools=names, upstream={
        tid: dict(scope="test", rows=[dict(product_id="PRD001", product="Phone", **r) for r in tables[name]])
        for tid, name in names.items()})


def decision_input(analysis):
    return SharedInput(instruction="Test", upstream={"T5": analysis.model_dump()})


class Insights(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.payload = evidence()
        self.model = self.enterContext(patch("app.agents.insights.structured_model"))

    async def test_report_keeps_partial_and_empty_tables(self):
        self.payload.upstream["T4"]["truncated"] = True
        self.payload.upstream["T1"]["rows"] = []
        result = await analyze(request(intent="report", objective="Show deliveries"), self.payload, None)
        self.assertEqual(result.findings[0].report.rows, ())
        partial = result.findings[-1]
        self.assertEqual(partial.sources, ["T4"])
        self.assertTrue(partial.report.truncated)
        self.assertEqual([r.units for r in partial.report.rows], [5, 20])
        self.assertTrue(result.limitations)
        self.model.assert_not_called()

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_report_response_handoff(self):
        from app.agents import response
        from app.agents.registry import registry

        req = request(intent="report", objective="Highest selling product in North region under Laptop category",
                      categories=["Laptops"], region="North", rankings=[dict(entity="product", metric="units_sold", direction="descending", limit=1)], departments=["sales"], start_date=None, end_date=None)
        names = ["get_regional_sales", "get_category_sales", "get_top_selling_products"]
        choices = [(registry.resolve("sales_agent", n), "department AI") for n in names]
        captured = {}
        original = response.respond

        def spy(payload):
            captured.update(payload.upstream)
            return original(payload)

        state = initialize_workflow(uuid4(), req.objective, req)
        with patch("app.agents.planning_agent.choose", return_value=choices), patch.object(response, "respond", spy):
            result = await orchestrate(state, lambda *a, **kw: None)
        self.assertEqual(result["status"], "completed", result["errors"])
        self.assertIn("Dell Inspiron 15", result["final_response"])
        self.assertIn("₹17,48,670", result["final_response"])
        findings = captured["T4"]["findings"]
        self.assertEqual(len(findings), 3)
        report = findings[2]["report"]
        self.assertEqual(findings[2]["sources"], ["T3"])
        self.assertEqual(report["region"], "North")
        self.assertEqual(report["categories"], ["Laptops"])
        self.assertEqual(report["rows"], result["task_results"]["T3"]["rows"])
        row, = report["rows"]
        self.assertEqual((row["product"], row["units"], row["revenue"]), ("Dell Inspiron 15", 33, "1748670"))
        self.model.assert_not_called()

    async def test_supply(self):
        analysis = await analyze(request(), self.payload, None)
        inv = analysis.findings[-1]
        self.assertEqual(inv.evidence["shortfall"], 14)
        self.assertEqual(inv.evidence["stockout_risk"], "yes")
        self.assertEqual(inv.evidence["incoming_in_time"], 5)
        self.assertEqual(len(inv.sources), 4)
        output = await decide(request(), decision_input(analysis), None)
        item, = output.recommendations
        self.assertEqual(item.quantity, 14)
        self.assertTrue(item.requires_approval)
        self.model.assert_not_called()
        for change in [dict(quantity=15), dict(product_id="bad"), dict(requires_approval=False),
                       dict(supporting_findings=["F9"]), dict(action="review_margin")]:
            with self.assertRaises(InvalidChoice):
                validate_decision(analysis, [item.model_copy(update=change)])
        with self.assertRaises(InvalidChoice):
            validate_decision(analysis, [item, item])

    async def test_missing_or_overdue(self):
        for kind in ["truncated", "overdue", "missing", "regional"]:
            payload = evidence()
            if kind == "truncated":
                payload.upstream["T4"]["truncated"] = True
            if kind == "overdue":
                payload.upstream["T4"]["rows"][0]["expected"] = "2026-11-29"
            if kind == "missing":
                del payload.upstream["T4"]
            req = request(region="West" if kind == "regional" else None)
            analysis = await analyze(req, payload, None)
            self.assertTrue(analysis.limitations)
            decision = await decide(req, decision_input(analysis), None)
            self.assertFalse(any(r.quantity for r in decision.recommendations))

    def test_growth_projection_and_margin(self):
        rows = self.payload.upstream["T1"]["rows"]
        rows[0].update(month="2026-09", units=50)
        rows.append(dict(rows[0], month="2026-11", units=30))
        result = calculate(request(start_date="2026-09-01", objective="Forecast next 10 days"),
                           self.payload, {"trend", "margin", "projection"})
        data = result.findings[0].evidence
        self.assertEqual(data["units_change_pct"], -40)
        self.assertEqual(data["projected_units"], 9)
        self.assertEqual(data["gross_margin_pct"], 25)

    async def test_rising_sales_intersect_low_stock_by_id(self):
        sales, stock = (self.payload.upstream[key]["rows"] for key in ("T1", "T2"))
        base, level = sales.pop(), stock.pop()
        for pid, before, after, units in [("A", 4, 8, 15), ("B", 8, 4, 10), ("C", 2, 2, 0),
                                          ("D", 4, 8, 16), ("E", 0, 4, 0)]:
            for month, count in (("2026-09", before), ("2026-11", after)):
                sales.append(dict(base, product_id=pid, units=count, month=month))
            stock.append(dict(level, product_id=pid, stock=units))
        req = request(intent="analysis", objective="Find products with rising sales and low stock",
                      start_date="2026-09-02")
        result = await analyze(req, self.payload, None)
        self.assertEqual([(f.product_id, f.kind) for f in result.findings], [("A", "sales"), ("A", "inventory")])
        stock[0]["stock"] = 16
        result = await analyze(req, self.payload, None)
        self.assertFalse(result.findings)
        self.assertIn("No confirmed products", result.limitations[0])

    async def test_decline_and_excess_intersection(self):
        sales = self.payload.upstream["T1"]["rows"]
        sales[0].update(month="2026-09")
        sales.append(dict(sales[0], month="2026-11", units=40))
        sales.append(dict(sales[0], product_id="P2"))
        self.payload.upstream["T2"]["rows"][0]["stock"] = 80
        req = request(objective="Declining sales and excess inventory", start_date="2026-09-01")
        result = await analyze(req, self.payload, None)
        self.assertEqual([f.product_id for f in result.findings], ["PRD001", "PRD001"])
        decision = await decide(req, decision_input(result), None)
        item, = decision.recommendations
        self.assertEqual(item.action, "review_clearance")
        self.assertEqual(len(item.supporting_findings), 2)

    async def test_contextual_feedback(self):
        messages = []
        def respond(prompt):
            messages.append(prompt.to_string())
            fid = "BAD" if len(messages) == 1 else "F2"
            return SimpleNamespace(content='{"insights":[{"finding_id":"' + fid + '","explanation":"Risk may rise."}]}')
        self.model.return_value = RunnableLambda(respond)
        output = await analyze(request(objective="Explain coverage risk"), self.payload, None)
        self.assertEqual(output.interpretations[0].finding_id, "F2")
        self.assertEqual(len(messages), 2)
        self.assertIn("BAD", messages[1])
        self.assertNotIn("Phone", messages[0])

    def test_numeric_citations_and_field_units(self):
        values = dict(stock=4, incoming_in_time=25, coverage_days=16.04, gross_margin_pct=15,
                      revenue_inr=100, maximum=50, stockout_risk="no")
        self.assertEqual(grounded_text("Watch [stock=4] and [coverage_days].", values),
                         "Watch stock 4 and coverage days 16.04.")
        self.assertIn("₹100", grounded_text("Recorded [revenue_inr=100].", values))
        self.assertIn("15%", grounded_text("Recorded [gross_margin_pct=15].", values))
        self.assertTrue(grounded_text("4 units on hand provide 16.04 days of coverage.", values))
        self.assertTrue(grounded_text("There is no shortfall.", values))
        for bad in ("[stock=25]", "[missing]", "[stock] days", "25 units on hand", "4% gross margin", "₹4",
                    "4 days of coverage", "Excess inventory is likely.", "There is a shortage.",
                    "Buy more now.", "Extra 200", "x"*301):
            self.assertIsNone(grounded_text(bad, values),bad)
        self.assertIsNone(grounded_text("There is no stockout risk.",dict(stock=2,stockout_risk="yes")))
        self.assertIsNone(grounded_text("Sales fell.",dict(units_change_pct=10)))

    def test_partial_batch_keeps_valid_finding_once(self):
        batch = dict(insights=[None,dict(finding_id="unknown",explanation="Unknown."),
            dict(finding_id="A",explanation="[stock=5]"),dict(finding_id="A",explanation="[stock=2]"),
            dict(finding_id="A",explanation="Duplicate."),dict(finding_id="B",explanation="5 units on hand.")])
        items, rejected = parse_insights(json.dumps(batch), {"A":{"stock":2},"B":{"stock":5}})
        self.assertEqual(rejected,4)
        self.assertEqual([x.finding_id for x in items],["A","B"])
        with self.assertRaises(InvalidChoice):
            parse_insights("{}", {})

    async def test_partial_insights_skip_retry_across_modes(self):
        for mode in ("groq", "ollama", "hybrid"):
            messages=[]
            def respond(prompt):
                messages.append(prompt.to_string())
                return SimpleNamespace(content=json.dumps({"insights":[
                    dict(finding_id="F1", explanation="Unverified [units=25]."),
                    dict(finding_id="F2", explanation="Delivery delays could erode the buffer.")]}))
            self.model.return_value = RunnableLambda(respond)
            with using(mode):
                result = await analyze(request(objective="Explain replenishment risk"),self.payload,None)
            self.assertEqual(result.interpretation_status,"partial")
            self.assertEqual(len(messages),1)
            self.assertEqual(result.interpretations[0].finding_id,"F2")
            self.assertIn("shortfall is 14",result.findings[-1].calculation)
            self.assertIn("lead_time_target",messages[0])
            decision = await decide(request(),decision_input(result),None)
            self.assertEqual(decision.recommendations[0].quantity,14)

    async def test_interpretation_failure_preserves_facts(self):
        self.model.return_value = RunnableLambda(lambda _:SimpleNamespace(content='{"insights":[]}'))
        output = await analyze(request(objective="Assess replenishment risk"), self.payload, None)
        self.assertEqual(output.interpretation_status,"unavailable")
        self.assertIn("before delivery", output.findings[-1].calculation)
        self.assertEqual(output.interpretations,[])

    def test_calculations_do_not_invent_missing_values(self):
        self.assertIsNone(explain({"stock":4}))
        self.assertIn("25%",explain({"gross_margin_pct":25}))
        self.assertIn("-50%",explain(dict(first_month="Aug",last_month="Nov",first_units=6,
                                          last_units=3,units_change_pct=-50)))
        self.assertIn("Confirmed arrivals cover",explain(dict(stock=1,lead_demand=3,lead_days=4,
            safety_stock=1,incoming_in_time=3,shortfall=0,stockout_risk="no")))

    async def test_hybrid_method_choice(self):
        calls = []
        def model(schema, name):
            calls.append(name)
            content = ('{"methods":["margin"]}' if name == "analysis_methods" else
                       '{"insights":[{"finding_id":"F1","explanation":"Margin is positive."}]}')
            return RunnableLambda(lambda _: SimpleNamespace(content=content))
        self.model.side_effect = model
        result = await analyze(request(objective="Evaluate business performance"), self.payload, None)
        self.assertEqual(result.findings[0].evidence["gross_margin_pct"], 25)
        self.assertEqual(calls, ["analysis_methods", "interpret_findings"])

    async def test_valid_priority(self):
        self.payload.upstream["T2"]["rows"].append(dict(product_id="P2", stock=5, maximum=60, reorder=10))
        analysis = await analyze(request(), self.payload, None)
        self.model.return_value = RunnableLambda(lambda _: SimpleNamespace(content='{"ordered_ids":["F3","F2"]}'))
        result = await decide(request(), decision_input(analysis), None)
        self.assertEqual([r.product_id for r in result.recommendations], ["P2", "PRD001"])
        self.model.assert_called_once()

    async def test_bad_priorities_withheld(self):
        self.payload.upstream["T2"]["rows"].append(dict(product_id="P2", stock=5, maximum=60, reorder=10))
        analysis = await analyze(request(), self.payload, None)
        self.model.return_value = RunnableLambda(lambda _: SimpleNamespace(content='{"ordered_ids":["fake"]}'))
        result = await decide(request(), decision_input(analysis), None)
        self.assertFalse(result.recommendations)
        self.assertIn("withheld", result.limitations[0])

    @unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
    async def test_graph_snapshot(self):
        req = request(products=["Redmi Note 13"])
        state = initialize_workflow(uuid4(), req.objective, req)
        result = await orchestrate(state, lambda *a, **kw: None)
        self.assertEqual(result["status"], "completed", result["errors"])
        self.assertEqual(result["task_results"]["T5"]["findings"][-1]["evidence"]["stock"], 4)
        self.assertIn("recommendations", result["task_results"]["T6"])
        self.model.assert_not_called()
