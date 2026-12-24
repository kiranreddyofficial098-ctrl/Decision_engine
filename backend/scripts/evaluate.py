"""Run from backend with python -m scripts.evaluate. No external provider calls."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from groq.resources.chat.completions import AsyncCompletions, Completions

from app.agents import execution
from app.core import config
from app.database import connection
from app.main import app
from app.orchestration.events import lookup
from app.schemas.purchase_order import PurchaseOrder
from app.services import diagnostics
from scripts.evaluation_cases import CASES, answers, references
from scripts.isolated_mongo import isolated_mongo


def cooperation(snapshot):
    """Verify actual ordering, shared inputs and mapped product populations."""
    events = snapshot["events"]
    starts, ends, active, peak = {}, {}, set(), 0
    for i, event in enumerate(events):
        tid = event["task_id"]
        if event["event"] == "task_started":
            active.add(tid)
            starts[tid] = i
            peak = max(peak, len(active))
        elif event["event"] in {"task_completed", "task_empty"}:
            active.discard(tid)
            ends[tid] = i
    tasks = snapshot["plan"]["tasks"]
    data = snapshot["task_results"]
    reads = {t["task_id"] for t in tasks if t["parameters"]}
    edges, mappings = 0, []
    for task in tasks:
        tid = task["task_id"]
        if tid not in ends or tid not in starts or ends[tid] <= starts[tid]:
            raise ValueError("Incomplete task lifecycle")
        if task["capability"] == "analyze" and set(task["depends_on"]) != reads:
            raise ValueError("Analysis did not receive every read")
        for src in task["depends_on"]:
            if ends[src] >= starts[tid]:
                raise ValueError("Premature task execution")
            edges += 1
        for field, link in task["input_mapping"].items():
            src = link["source_task"]
            if field != "products" or link["source_field"] != "product_ids" or src not in task["depends_on"]:
                raise ValueError("Unexpected projection")
            def ids(key):
                return {row["product_id"] for row in data[key]["rows"]}
            if not ids(src) or ids(src) != ids(tid):
                raise ValueError("Product handoff mismatch")
            mappings.append((src,tid))
    return dict(tasks=len(tasks), edges=edges, mapped=len(mappings), peak=peak)


def score(expected, actual):
    correct = sum(pid in actual and actual[pid] == value for pid, value in expected.items())
    return dict(expected=len(expected), returned=len(actual), correct=correct,
                missing=sorted(expected.keys()-actual.keys()), extra=sorted(actual.keys()-expected.keys()),
                wrong_values=sorted(pid for pid in actual.keys() & expected.keys() if actual[pid] != expected[pid]),
                exact=expected == actual)


async def review(client, snapshot, expected, secret):
    items = snapshot["reviews"]
    if (not items or not snapshot["requires_approval"] or any(r["status"] != "pending" or r["order_id"] for r in items)
            or {r["proposal"]["product_id"]: r["proposal"]["quantity"] for r in items} != expected):
        raise ValueError("Approval pause or proposed quantities incorrect")
    for item in items:
        proposal = item["proposal"]
        path = f"/reviews/{snapshot['workflow_id']}/{proposal['id']}"
        kwargs = dict(json={"decision":"approve"})
        if (await client.post(path, **kwargs)).status_code != 403:
            raise ValueError("Unauthorized decision accepted")
        kwargs["headers"] = {"Authorization": "Bearer " + secret}
        approved = (await client.post(path, **kwargs)).raise_for_status().json()
        if approved["status"] != "executed" or not approved["order_id"]:
            raise ValueError("Simulated execution failed")
        saved = execution.ledger().find_one({"_id":proposal["id"]})
        order = PurchaseOrder.model_validate(saved["order"])
        line, = order.items
        if (line.product_id != proposal["product_id"] or line.quantity != expected[line.product_id]
                or order.supplier_id != proposal["supplier_id"]):
            raise ValueError("Approved order differs from the recommendation")
        if (await client.post(path, **kwargs)).status_code != 409:
            raise ValueError("Duplicate review allowed")
    final = (await client.get("/workflows/"+snapshot["workflow_id"])).raise_for_status().json()
    if final["status"] != "completed" or final["requires_approval"]:
        raise ValueError("Review did not finish")
    return len(items)


async def run_one(client, name, expected, secret, records):
    fixture = CASES[name]
    reply = {"choices":[{"index":0, "finish_reason":"stop",
             "message":{"role":"assistant", "content":json.dumps(fixture)}}]}
    start = perf_counter()
    with patch.object(Completions, "create", return_value=reply):
        response = (await client.post("/chat", json={"message":fixture["objective"]})).raise_for_status()
    workflow = response.json()["workflow"]
    if not workflow:
        raise ValueError("Expected a workflow")
    path = "/workflows/" + workflow["workflow_id"]
    (await client.post(path+"/start")).raise_for_status()
    await asyncio.wait_for(lookup(UUID(workflow["workflow_id"])).runner, 90)
    snapshot = (await client.get(path)).raise_for_status().json()
    elapsed = round(1000*(perf_counter()-start), 2)
    if snapshot["status"] != ("waiting_for_approval" if name == "reorder" else "completed"):
        raise ValueError(f"Unexpected status {snapshot['status']} {snapshot['errors']}")
    if snapshot["errors"] or not snapshot["final_response"]:
        raise ValueError("Missing response or workflow errors")
    stats = cooperation(snapshot)
    if stats["mapped"] != int(name in ("top_stock","low_sales")):
        raise ValueError("Unexpected mapping count")
    actual = answers(name, snapshot)
    quality = score(expected, actual)
    reviews = await review(client, snapshot, expected, secret) if name == "reorder" else 0
    attempts = [r for r in records if r["trace_id"] == response.headers["X-Trace-ID"]]
    if len(attempts) != 1 or attempts[0]["outcome"] != "success":
        raise ValueError("Unexpected model call budget")
    return dict(name=name, route=snapshot["plan"]["template"] or "dynamic", ms=elapsed,
                simulated_calls=len(attempts), retries=sum(r["retry"] for r in attempts),
                approvals=reviews, expected_values=expected, actual_values=actual, **stats, **quality)


async def evaluate(db, repeats):
    expected = references(db)
    records, rows = [], []
    secret = uuid4().hex
    baseline = list(db.inventory.find().sort("_id")), db.purchase_orders.count_documents({})
    with (patch.object(config, "GROQ_API_KEY", "offline-evaluation"),
          patch.object(config, "ADMIN_KEY", secret),
          patch.object(diagnostics.logger, "info", side_effect=lambda line: records.append(json.loads(line))),
          patch.object(AsyncCompletions, "create", side_effect=AssertionError("Unexpected additional model call"))):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for i in range(repeats):
                for name in CASES:
                    try:
                        row = await run_one(client, name, expected[name], secret, records)
                    except Exception as exc:
                        row = dict(name=name, exact=False, error=type(exc).__name__)
                        print(name, str(exc)[:200])
                    rows.append(dict(repetition=i+1, **row))
    if baseline != (list(db.inventory.find().sort("_id")), db.purchase_orders.count_documents({})):
        raise RuntimeError("Business inventory or purchase order count changed during evaluation")
    return rows


def report(rows):
    passed = sum(r["exact"] for r in rows)
    lines = ["# Phase 9 evaluation", "", f"**{passed}/{len(rows)} runs passed**", "",
             "Local API and LangGraph with a temporary MongoDB copy. Model responses are fixtures.",
             "Times include chat through the first terminal snapshot or approval pause, excluding Admin review.",
             "Matches require the correct product ID and values. Peak counts overlapping tasks.", "",
             "| Scenario | Passed | Median ms | Matches / expected | Returned | Peak | Edges | Mappings | Simulated calls |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name in CASES:
        group = [r for r in rows if r["name"] == name]
        count = sum(r["exact"] for r in group)
        valid = [r for r in group if "ms" in r]
        if not valid:
            lines.append(f"| {name} | 0/{len(group)} | error | — | — | — | — | — | — |")
            continue
        def total(key):
            return sum(r[key] for r in valid)
        lines.append(f"| {name} | {count}/{len(group)} | {median(r['ms'] for r in valid):.1f} "
                     f"| {total('correct')} / {total('expected')} | {total('returned')} "
                     f"| {max(r['peak'] for r in valid)} | {total('edges')} | {total('mapped')} | {total('simulated_calls')} |")
    lines.extend(["", "Counts are summed over completed repetitions. Peak is the maximum per run.",
                  "An edge is a checked prerequisite. A mapping also checks that the consumer received the selected product IDs.",
                  "", "## Decision checks", "",
                  "Sales trends compare the first and last calendar months in the requested period. "
                  "Growth requires positive baseline units. The 90-day period starts September 2, so its first month is partial. "
                  "Low stock includes equality with the reorder threshold.",
                  "November reorder quantity is lead-time demand rounded up plus safety stock, minus stock and timely receipts. "
                  "Overdue deliveries and maximum stock constraints are checked separately.",
                  "", "## Approval and scope", "",
                  f"Isolated approvals checked including unauthorized and duplicate attempts: {sum(r.get('approvals',0) for r in rows)}.",
                  "These scores assess the workflow given the supplied interpretation. They do not measure live Groq accuracy or latency."])
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, choices=range(1,11), default=3)
    args = parser.parse_args()
    source = connection.get_database()
    with isolated_mongo() as client:
        db = client.phase9
        for name in ("products","customers","suppliers","inventory","orders","purchase_orders","stock_movements"):
            docs = list(source[name].find())
            if not docs:
                raise RuntimeError(f"Missing snapshot data in {name}")
            db[name].insert_many(docs)
        with (patch.object(connection, "get_client", return_value=client),
              patch.object(connection, "MONGODB_DATABASE", db.name)):
            if execution.ledger().database.client is not client:
                raise RuntimeError("Isolated ledger required")
            rows = asyncio.run(evaluate(db, args.repeats))
    folder = Path(__file__).resolve().parents[2] / "evaluation"
    folder.mkdir(exist_ok=True)
    result = dict(timestamp=datetime.now(timezone.utc).isoformat(), mode="offline", fixtures=CASES, runs=rows)
    (folder/"phase9.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf8")
    summary = report(rows)
    (folder/"phase9.md").write_text(summary, encoding="utf8")
    print(summary.encode("ascii","replace").decode())
    return 0 if all(row["exact"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
