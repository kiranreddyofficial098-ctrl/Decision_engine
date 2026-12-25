import os
import unittest
from collections import Counter
from unittest.mock import patch
from uuid import uuid4

from app.agents.operations import CATALOG, HISTORY, STOCK, SUPPLIERS, evaluate
from app.schemas.business_request import BusinessRequest
from app.schemas.insights import SharedInput
from app.schemas.research import FilterError


def rank(metric="revenue", direction="descending", limit=2):
    return dict(entity="product", metric=metric, direction=direction, limit=limit, per=None, within=None)


def step(kind, source=0, index=0, *groups):
    return dict(kind=kind, source=source, index=index, groups=list(groups))


def request(**changes):
    data = dict(intent="analysis", objective="Compare eligible results", departments=["sales"],
                rankings=[rank()], conditions=[dict(metric="gross_margin", operator="lt", value=15)],
                metrics=["revenue"], products=[], categories=[], start_date=None, end_date=None,
                clarification_question=None)
    return BusinessRequest(**{**data, **changes})


def inputs(stock=False):
    tables = {
        CATALOG: [dict(product_id=p, product=p, category=c) for p,c in zip("ABC","XXY")],
        HISTORY: [dict(product_id=p, revenue=r, profit=g, cost=r-g, units=u, region=region)
                  for p,r,g,u,region in [("A",800,400,1,"North"), ("A",200,100,1,"South"),
                                         ("B",900,90,3,"North"), ("C",500,40,6,"South")]],
    }
    if stock:
        tables[STOCK] = [dict(product_id=p,stock=n,safety=5,reorder=7) for p,n in zip("ABC",[8,3,6])]
        tables[SUPPLIERS] = [dict(product_id=p,supplier="S",lead_days=4) for p in "ABC"]
    return SharedInput(instruction="Test", tools={k:k for k in tables},
                       upstream={k:dict(rows=v,scope=k) for k,v in tables.items()})


def results(req, stock=False):
    return [[r.product for r in f.report.rows] for f in evaluate(req,inputs(stock),None).findings]


class OperationTests(unittest.TestCase):
    def test_compile_rank_and_totals_without_step_numbers(self):
        req = request(objective="Rank one product per region per category then total by region",
                      conditions=[], rankings=[rank(limit=1)], totals_by=[["region"]])
        self.assertEqual([(s.kind,s.source,s.index,s.groups) for s in req.operations],
                         [("rank",0,1,["region","category"]),("aggregate",1,0,["region"])])
        rows = evaluate(req,inputs(),None).findings[0].report.rows
        self.assertEqual({r.region:r.revenue for r in rows},{"North":900,"South":700})
        self.assertEqual(BusinessRequest.model_validate_json(req.model_dump_json()),req)

    def test_rollups_have_one_source(self):
        req = request(conditions=[], rankings=[], totals_by=[["category"],[]])
        self.assertEqual(evaluate(req,inputs(),None).findings[0].report.rows[0].revenue,2400)
        ambiguous = request(rankings=[rank(),rank("units_sold")],conditions=[],totals_by=[["category"]])
        self.assertTrue(ambiguous.clarification_question)
        with self.assertRaises(ValueError):
            request(intent="write",rankings=[],conditions=[],totals_by=[["category"]])

    def test_order_and_empty_selection(self):
        self.assertEqual(results(request(objective="Filter margins then rank by revenue")), [["B","C"]])
        self.assertEqual(results(request(objective="Rank by revenue then check margins")), [["B"]])
        self.assertEqual(results(request(rankings=[rank(limit=1)], operations=[
            step("rank",0,1),step("filter",1)])), [[]])

    def test_branches_and_reranking(self):
        ranks = [rank(),rank("units_sold",limit=1)]
        self.assertEqual(results(request(rankings=ranks, conditions=[])), [["A","B"],["C"]])
        self.assertEqual(results(request(rankings=ranks, conditions=[], operations=[
            step("rank",0,1),step("rank",1,2)])), [["B"]])

    def test_registered_evidence(self):
        for reference, expected in [("safety_stock",["B"]),("reorder_level",["B","C"])]:
            req = request(conditions=[dict(metric="current_stock",operator="lt",reference_metric=reference),
                                      dict(metric="revenue",operator="gte",value=500)])
            self.assertEqual(results(req,True),[expected])

    def test_grouped_selection_totals_and_events(self):
        req = request(rankings=[rank(limit=1)],conditions=[],operations=[
            step("rank",0,1,"region","category"),step("aggregate",1,0,"region")])
        events = []
        report = evaluate(req,inputs(),lambda *args: events.append(args)).findings[0].report
        self.assertEqual({r.region:r.revenue for r in report.rows},{"North":900,"South":700})
        self.assertEqual(events,[(f"operation_{state}",f"O{i}") for i in [1,2] for state in ["started","completed"]])

    def test_filter_group_total(self):
        req = request(rankings=[],conditions=[dict(metric="revenue",operator="gt",value=1500)],
                      operations=[step("aggregate",0,0,"category"),step("filter",1)])
        rows = evaluate(req,inputs(),None).findings[0].report.rows
        self.assertEqual([(r.category,r.revenue) for r in rows],[("X",1900)])

    def test_invalid_graph(self):
        for ops in [[step("filter",1),step("rank",1,1)], [step("filter"),step("rank",3,1)],
                    [step("filter"),step("rank",1,2)], [step("rank",0,1)],
                    [step("filter"),step("rank",1,1,"region","region")]]:
            with self.subTest(ops=ops), self.assertRaises(ValueError):
                request(operations=ops)
        with self.assertRaises(ValueError):
            request(intent="write",conditions=[],operations=[step("rank",0,1)])

    def test_partial_input_rejected(self):
        payload = inputs()
        payload.upstream[HISTORY]["truncated"] = True
        with self.assertRaises(FilterError):
            evaluate(request(),payload,None)


@unittest.skipUnless(os.getenv("NEXORA_SNAPSHOT_TESTS") == "1", "Requires local snapshot")
class SnapshotTests(unittest.IsolatedAsyncioTestCase):
    async def test_stock_then_rank(self):
        from app.database.connection import get_database, get_client
        from app.orchestration.graph import initialize_workflow
        from app.orchestration.orchestrator import orchestrate

        db = get_database()
        self.addCleanup(get_client.cache_clear)
        self.addCleanup(db.client.close)
        eligible = {r["product_id"] for r in db.inventory.find() if r["current_stock"] < r["safety_stock"]}
        units = Counter()
        for order in db.orders.find({"status":"Delivered"}):
            for line in order["items"]:
                units[line["product_id"]] += line["quantity"]
        expected = sorted(eligible,key=lambda p:(-units[p],p))[:3]
        self.assertTrue(expected)
        req = request(objective="Rank the top three products below safety stock by units sold",
                      metrics=["units_sold","current_stock"], rankings=[rank("units_sold",limit=3)],
                      conditions=[dict(metric="current_stock",operator="lt",reference_metric="safety_stock")])
        state = initialize_workflow(uuid4(),req.objective,req)
        with patch("app.agents.selection.structured_model",side_effect=AssertionError), \
             patch("app.agents.dependencies.structured_model",side_effect=AssertionError):
            result = await orchestrate(state,lambda *a,**kw:None)
        self.assertEqual(result["status"],"completed",result["errors"])
        report, = [f["report"] for t in result["task_results"].values()
                   for f in t.get("findings",[]) if f.get("report")]
        self.assertEqual([(r["product_id"],r["units"]) for r in report["rows"]],
                         [(p,units[p]) for p in expected])
