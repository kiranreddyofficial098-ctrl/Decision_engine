import unittest
from scripts.evaluate import cooperation, score


class EvaluationTests(unittest.TestCase):
    def test_correct_ids_with_wrong_quantities_fail(self):
        result = score({"A": 1, "B": 2, "C": 5}, {"A": 1, "B": 20, "D": 5})
        self.assertEqual(result["correct"], 1)
        self.assertEqual(result["wrong_values"], ["B"])
        self.assertEqual(result["missing"], ["C"])
        self.assertEqual(result["extra"], ["D"])
        self.assertFalse(result["exact"])

    def test_dependency_order_and_id_mismatches_fail(self):
        read = dict(parameters={"monthly": False}, capability="read", depends_on=[], input_mapping={})
        tasks = [dict(read, task_id="T1"), dict(read, task_id="T2", depends_on=["T1"],
                 input_mapping={"products":{"source_task":"T1","source_field":"product_ids"}})]
        events = [dict(event="task_"+event, task_id=tid) for tid in ("T1","T2")
                  for event in ("started","completed")]
        data = {tid: {"rows":[{"product_id":"P1"}]} for tid in ("T1","T2")}
        run = dict(plan={"tasks":tasks}, events=events, task_results=data)
        self.assertEqual(cooperation(run)["mapped"], 1)
        data["T2"]["rows"][0]["product_id"] = "P2"
        with self.assertRaisesRegex(ValueError, "handoff"):
            cooperation(run)
        events[1], events[2] = events[2], events[1]
        with self.assertRaisesRegex(ValueError, "Premature"):
            cooperation(run)
