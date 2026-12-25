import json
import unittest

from pydantic import ValidationError

from app.services.diagnostics import InvalidChoice
from app.services.request_contract import RequestParser


def draft(**fields):
    data = dict(intent="analysis", objective="Review inventory", departments=["inventory"],
                products=["PRD001"], categories=[], metrics=["current_stock"], region="North",
                start_date=None, end_date=None, clarification_question=None)
    return json.dumps({**data, **fields})


class RequestRepairTests(unittest.TestCase):
    def rejected(self, **fields):
        parser = RequestParser()
        with self.assertRaises(ValidationError):
            parser.parse(draft(**fields))
        return parser

    def test_operand_repair_preserves_valid_siblings_and_ignores_write_fields(self):
        good = dict(metric="current_stock",operator="gt",value=2)
        for bad in [dict(value=None,reference_metric=None),dict(value=5,reference_metric="safety_stock")]:
            parser = self.rejected(conditions=[good,dict(metric="current_stock",operator="lt",**bad)])
            result = parser.parse(draft(intent="write",write_action="purchase_order",order_quantity=80,
                products=["PRD002"],region="East",clarification_question="Which item?",
                conditions=[dict(good,value=100),dict(metric="revenue",operator="gt",reference_metric="reorder_level")]))
            self.assertEqual((result.intent,result.products,result.region),("analysis",["PRD001"],"North"))
            self.assertIsNone(result.write_action)
            self.assertIsNone(result.order_quantity)
            self.assertIsNone(result.clarification_question)
            self.assertEqual(result.conditions[0].value,2)
            second = result.conditions[1]
            self.assertEqual((second.metric,second.operator,second.reference_metric,second.value),
                             ("current_stock","lt","reorder_level",None))

    def test_leaf_patch_and_missing_field(self):
        parser = self.rejected(conditions=[dict(metric="current_stock",operator="wrong",value=6)])
        result = parser.parse(json.dumps(dict(conditions=[dict(operator="gt")])))
        self.assertEqual(result.conditions[0].value,6)
        parser = self.rejected(start_date="2026-03-01")
        result = parser.parse(draft(start_date="2026-04-01",end_date="2026-04-30"))
        self.assertEqual(result.start_date,"2026-03-01")
        self.assertEqual(result.end_date,"2026-04-30")

    def test_write_cannot_be_changed_into_read(self):
        parser = self.rejected(intent="write",write_action="purchase_order",order_quantity=5,
                               departments=["invalid"])
        result = parser.parse(draft(intent="report",products=[],order_quantity=None))
        self.assertEqual((result.intent,result.write_action,result.order_quantity),("write","purchase_order",5))
        self.assertEqual(result.products,["PRD001"])

    def test_ranking_metric_keeps_count_direction_and_entity(self):
        parser = self.rejected(rankings=[dict(entity="product",metric="unknown",limit=4,direction="ascending")])
        result = parser.parse(draft(rankings=[dict(entity="category",metric="profit",limit=2,direction="descending")]))
        rank, = result.rankings
        self.assertEqual((rank.entity,rank.metric,rank.limit,rank.direction),("product","profit",4,"ascending"))

    def test_missing_or_invalid_corrections_are_not_accepted(self):
        bad = dict(metric="current_stock",operator="gt")
        for patch_data in [{},dict(conditions=[]),dict(conditions=[bad]),
                           dict(conditions=[dict(bad,reference_metric="revenue")])]:
            parser = self.rejected(conditions=[bad])
            with self.assertRaises((InvalidChoice,ValidationError)):
                parser.parse(json.dumps(patch_data))

    def test_merge_all_errors_without_diagnostic_truncation(self):
        parser = self.rejected(conditions=[dict(metric="current_stock",operator="invalid",value=i)
                                           for i in range(15)])
        result = parser.parse(draft(conditions=[dict(operator="gt",value=99) for _ in range(15)]))
        self.assertEqual([c.value for c in result.conditions],list(range(15)))

    def test_extra_fields_and_invalid_inputs_do_not_leak(self):
        parser = self.rejected(secret="unexpected", monthly="wrong")
        result = parser.parse(json.dumps({"monthly":True,"intent":"write","other":True}))
        self.assertTrue(result.monthly)
        self.assertEqual(result.intent,"analysis")
        self.assertNotIn("secret",parser.hint)

    def test_missing_threshold_preserves_other_comparisons(self):
        parser = RequestParser("Inventory with stock above 10 and revenue below 3000")
        first = dict(metric="current_stock",operator="gt",value=10)
        with self.assertRaises(InvalidChoice):
            parser.parse(draft(conditions=[first]))
        result = parser.parse(draft(conditions=[dict(metric="revenue",operator="lt",value=3000)]))
        self.assertEqual([(c.metric,c.value) for c in result.conditions],
                         [("current_stock",10),("revenue",3000)])
