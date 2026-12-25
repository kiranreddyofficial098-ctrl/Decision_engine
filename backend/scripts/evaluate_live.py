"""Opt-in provider evaluation of request understanding only. Never dispatch a plan."""
import argparse
from collections import Counter
import json
import logging
import time
from statistics import mean

from app.services import diagnostics, providers
from app.services.llm_service import understand, ProviderFailure


def comparisons(request):
    return {(c.metric, c.operator, c.value, c.reference_metric) for c in request.conditions}


def ranks(request):
    return {(r.entity,r.metric,r.direction,r.limit,r.within,r.per) for r in request.rankings}


def unrestricted(request):
    return not (request.products or request.categories or request.supplier or request.customer
                or request.conditions or request.filters or request.totals_by or request.operations)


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
    ("Identify the highest-revenue product in the two worst-performing categories in North by sales and check its inventory.",
     lambda r: r.region=="North" and set(r.departments)=={"sales","inventory"}
     and unrestricted(r) and r.requires_dependency_planning and ranks(r)=={
         ("category","units_sold","ascending",2,None,None), ("product","revenue","descending",1,"category",None)}),
    ("Find the two most profitable categories in each region and identify the lowest-selling product within each of them.",
     lambda r: r.intent=="report" and not r.region and unrestricted(r) and ranks(r)=={
         ("category","profit","descending",2,None,"region"), ("product","units_sold","ascending",1,"category","category")}),
    ("Find the three most profitable products and identify their suppliers.",
     lambda r: set(r.departments)=={"sales","inventory"} and r.requires_dependency_planning
     and ranks(r)=={("product","profit","descending",3,None,None)} and unrestricted(r) and not r.region),
    ("Show me all products manufactured by Samsung that are currently in stock.",
     lambda r: r.products==["Samsung"] and not r.supplier and "inventory" in r.departments
     and comparisons(r)=={("current_stock","gt",0,None)}),
    ("Rank the four lowest-revenue products with a gross margin above 12%.",
     lambda r: ranks(r)=={("product","revenue","ascending",4,None,None)}
     and comparisons(r)=={("gross_margin","gt",12,None)}
     and [(s.kind,s.source) for s in r.operations]==[("filter",0),("rank",1)]),
    ("For each category show the two best selling products by units sold.",
     lambda r: ranks(r)=={("product","units_sold","descending",2,None,"category")}),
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


def evaluate(budget, *, start_case=1, interval=0, once=False):
    capture = Capture()
    diagnostics.logger.addHandler(capture)
    correct = cases = calls = 0
    outcomes = []
    try:
        while calls < budget:
            index = (start_case-1+cases) % len(CASES)
            if cases and interval:
                time.sleep(interval)
            message, check = CASES[index]
            cases += 1
            start = len(capture.records)
            stop = False
            with diagnostics.trace():
                try:
                    request = understand(message, [], max_attempts=min(2, budget-calls))
                    passed = not request.clarification_question and check(request)
                    correct += int(passed)
                    outcome = "pass" if passed else "clarification" if request.clarification_question else "wrong_intent"
                except ProviderFailure as error:
                    outcome = f"http_{error.status}"
                    stop = error.status != 502
            events = capture.records[start:]
            sent = sum(e["provider_called"] for e in events)
            calls += sent
            outcomes.append(dict(case=index+1, outcome=outcome, calls=sent))
            if stop or not sent or len(events) != events[-1]["attempt"] or (once and cases==len(CASES)):
                break
    finally:
        diagnostics.logger.removeHandler(capture)
    attempts = [e for e in capture.records if e["provider_called"]]
    retries = [e for e in attempts if e["attempt"] == 2]
    tokens = [e["tokens"]["total"] for e in attempts if e["tokens"]["total"] is not None]
    failures = Counter(field for e in attempts if e["outcome"] != "success"
                       for field in ({i["field"] for i in e.get("issues", [])} or {"$provider"}))
    return dict(mode=providers.mode.get(),model=providers.model_name(),
                cases=cases, calls=calls, retries=len(retries), results=outcomes,
                first_pass_correct_pct=percent(sum(x["outcome"]=="pass" and x["calls"]==1 for x in outcomes), cases),
                first_pass_pct=percent(sum(e["attempt"] == 1 and e["outcome"] == "success" for e in attempts), cases),
                retry_success_pct=percent(sum(e["outcome"] == "success" for e in retries), len(retries)),
                semantic_accuracy_pct=percent(correct, cases), failures_by_field=failures,
                avg_tokens_per_call=round(mean(tokens), 2) if tokens else None, calls_with_usage=len(tokens))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--provider",choices=("groq","hybrid","ollama"),default="groq")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--start-case", type=int, choices=range(1,len(CASES)+1), default=1)
    parser.add_argument("--interval",type=int,default=20,help="Seconds between cases")
    parser.add_argument("--once",action="store_true",help="Stop after a single pass through the suite")
    args = parser.parse_args()
    if not args.live:
        print("Offline preview. No calls made.")
        for index,(message, _) in enumerate(CASES,1):
            print(index,message)
        return
    if not args.max_calls or args.max_calls < 1:
        parser.error("--live requires a positive --max-calls budget including retries")
    if args.interval<0:
        parser.error("--interval must be nonnegative")
    with providers.using(args.provider):
        report = evaluate(args.max_calls,start_case=args.start_case,interval=args.interval,once=args.once)
    print(json.dumps(report, indent=2))
    if report["semantic_accuracy_pct"] != 100 or (args.once and report["cases"] != len(CASES)):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
