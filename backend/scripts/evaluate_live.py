"""Opt-in Groq evaluation of request understanding only. Never dispatch a plan."""
import argparse
from collections import Counter
import json
import logging
from statistics import mean

from app.services import diagnostics
from app.services.llm_service import understand, ProviderFailure


def comparisons(request):
    return {(c.metric, c.operator, c.value, c.reference_metric) for c in request.conditions}


CASES = [
    ("Find products with rising sales and low stock over the last 90 days.",
     lambda r: r.intent == "analysis" and r.monthly and set(r.departments) == {"sales", "inventory"}
     and (r.start_date, r.end_date) == ("2026-09-02", "2026-11-30")
     and comparisons(r) == {("sales_growth", "gt", 0, None), ("current_stock", "lte", None, "reorder_level")}),
    ("Show the top three products by revenue.",
     lambda r: r.intent == "report" and len(r.rankings) == 1 and not r.conditions
     and r.rankings[0].model_dump() == dict(entity="product", metric="revenue", limit=3,
                                            direction="descending", within=None, per=None)),
    ("Find products with gross margin below 20% and current stock over 50 units.",
     lambda r: r.intent == "analysis" and comparisons(r) == {
         ("gross_margin", "lt", 20, None), ("current_stock", "gt", 50, None)}),
    ("Which products have current stock below safety stock?",
     lambda r: r.intent == "analysis" and comparisons(r) == {("current_stock", "lt", None, "safety_stock")}),
]


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        event = json.loads(record.getMessage())
        if event["trace_id"] == diagnostics.trace_id.get() and event["operation"] == "business_request":
            self.records.append(event)


def percent(n, d):
    return round(100*n/d, 2) if d else None


def evaluate(budget):
    capture = Capture()
    diagnostics.logger.addHandler(capture)
    correct = cases = calls = 0
    try:
        while calls < budget:
            message, check = CASES[cases % len(CASES)]
            cases += 1
            start = len(capture.records)
            stop = False
            with diagnostics.trace():
                try:
                    request = understand(message, [], max_attempts=min(2, budget-calls))
                    correct += bool(not request.clarification_question and check(request))
                except ProviderFailure as error:
                    stop = error.status != 502
            events = capture.records[start:]
            sent = sum(e["provider_called"] for e in events)
            calls += sent
            if stop or not sent or len(events) != events[-1]["attempt"]:
                break
    finally:
        diagnostics.logger.removeHandler(capture)
    attempts = [e for e in capture.records if e["provider_called"]]
    retries = [e for e in attempts if e["attempt"] == 2]
    tokens = [e["tokens"]["total"] for e in attempts if e["tokens"]["total"] is not None]
    failures = Counter(field for e in attempts if e["outcome"] != "success"
                       for field in ({i["field"] for i in e.get("issues", [])} or {"$provider"}))
    return dict(cases=cases, calls=calls, retries=len(retries),
                first_pass_pct=percent(sum(e["attempt"] == 1 and e["outcome"] == "success" for e in attempts), cases),
                retry_success_pct=percent(sum(e["outcome"] == "success" for e in retries), len(retries)),
                semantic_accuracy_pct=percent(correct, cases), failures_by_field=failures,
                avg_tokens_per_call=round(mean(tokens), 2) if tokens else None, calls_with_usage=len(tokens))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--max-calls", type=int)
    args = parser.parse_args()
    if not args.live:
        print("Offline preview. No calls made.")
        for message, _ in CASES:
            print(message)
        return
    if not args.max_calls or args.max_calls < 1:
        parser.error("--live requires a positive --max-calls budget including retries")
    print(json.dumps(evaluate(args.max_calls), indent=2))


if __name__ == "__main__":
    main()
