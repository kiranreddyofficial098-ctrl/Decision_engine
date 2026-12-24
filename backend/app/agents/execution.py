"""Standalone MongoDB simulation. One atomic document per exact proposal."""
from datetime import datetime, timedelta, timezone
from typing import Literal, TypedDict
from uuid import UUID, uuid5

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt
from pydantic import Field

from app.database.connection import get_database
from app.schemas.base import Money, Record, Units
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.research import Query, FilterError
from app.tools.product_tools import products


class Proposal(Record):
    id: UUID
    workflow_id: UUID
    product_id: str
    product: str
    quantity: Units
    supplier_id: str
    supplier: str
    lead_days: int = Field(ge=0)
    unit_cost: Money
    total: Money
    stock: int
    maximum: int
    incoming: int
    source: Literal["request", "recommendation"]


class Review(Record):
    decision: Literal["approve", "reject"]


class Conflict(Exception):
    pass


def ledger():
    return get_database().get_collection("simulation_reviews")


def event(name, role):
    return dict(event=name, role=role, at=datetime.now(timezone.utc).isoformat())


def quote(workflow_id, product, quantity, source):
    db = get_database()
    pid = product["_id"]
    supplier = db.suppliers.find_one({"_id": product["supplier_id"]})
    inventory = db.inventory.find_one({"product_id": pid})
    if not supplier or not inventory:
        raise FilterError("Missing supplier or inventory. No order proposed.")
    incoming = sum(line["quantity"] for po in db.purchase_orders.find(
        {"status": {"$in": ["Ordered", "In Transit"]}, "items.product_id": pid})
        for line in po["items"] if line["product_id"] == pid)
    cost = product["cost_price"].to_decimal()
    if inventory["current_stock"] + incoming + quantity > inventory["max_stock_level"]:
        raise FilterError(f"{pid} would exceed maximum stock including outstanding deliveries.")
    return Proposal(id=uuid5(workflow_id, pid), workflow_id=workflow_id, product_id=pid,
                    product=product["name"], quantity=quantity, supplier_id=product["supplier_id"],
                    supplier=supplier["name"], lead_days=supplier["lead_time_days"], unit_cost=cost,
                    total=quantity*cost, stock=inventory["current_stock"],
                    maximum=inventory["max_stock_level"], incoming=incoming, source=source)


def propose_orders(state, output):
    req = state.business_request
    proposals, warnings = [], []
    if req.intent == "write":
        if req.write_action != "purchase_order" or len(req.products) != 1 or not req.order_quantity or req.order_quantity < 1:
            return [], ["Only a simulated purchase order for one named product and a positive quantity is supported."]
        matches = products(Query(products=req.products, categories=req.categories, supplier=req.supplier or None))
        if len(matches) != 1 or not any(
                req.products[0].casefold() in {p["name"].casefold(), p["_id"].casefold()} for p in matches.values()):
            return [], ["Specify one exact product name or ID and quantity."]
        items = [(next(iter(matches.values())), req.order_quantity, "request")]
    else:
        from app.agents.insights import validate_decision
        from app.schemas.insights import Analysis, Decision
        results = output["task_results"].values()
        decision = Decision.model_validate(next(v for v in results if "recommendations" in v))
        analysis = Analysis.model_validate(next(v for v in results if "findings" in v))
        validate_decision(analysis, decision.recommendations)
        items = [(get_database().products.find_one({"_id": r.product_id}), r.quantity, "recommendation")
                 for r in decision.recommendations if r.action == "reorder_product"]
    for product, qty, source in items:
        if not product:
            warnings.append("Product unavailable. No order proposed.")
            continue
        try:
            proposals.append(quote(state.workflow_id, product, qty, source))
        except FilterError as exc:
            warnings.append(str(exc))
    return proposals, warnings


def save_pending(proposal):
    record = {"_id": str(proposal.id), "proposal": proposal.model_dump(mode="json"),
              "status": "pending", "audit": [event("proposed", "user")]}
    ledger().insert_one(record)
    return record


def commit(proposal, decision):
    data = proposal.model_dump(mode="json")
    changes = {}
    audit = []
    if decision == "reject":
        status = "rejected"
    elif decision == "approve":
        product = get_database().products.find_one({"_id": proposal.product_id})
        try:
            current = quote(proposal.workflow_id, product, proposal.quantity, proposal.source) if product else None
        except FilterError:
            current = None
        if current != proposal:
            status = "stale"
        else:
            now = datetime.now(timezone.utc)
            order = PurchaseOrder(_id="SIM-" + str(proposal.id), supplier_id=proposal.supplier_id,
                                  order_date=now, expected_date=now + timedelta(days=proposal.lead_days),
                                  status="Ordered", items=[dict(product_id=proposal.product_id,
                                  quantity=proposal.quantity, unit_cost=proposal.unit_cost)])
            changes["order"] = order.to_mongo()
            status = "executed"
            audit.append(event("approved", "admin"))
    else:
        raise Conflict("Invalid review.")
    changes["status"] = status
    audit.append(event(status, "execution_agent" if status == "executed" else "admin"))
    # The approval, simulated order and audit entries succeed or fail together.
    updated = ledger().update_one({"_id": str(proposal.id), "status": "pending", "proposal": data},
                                  {"$set": changes, "$push": {"audit": {"$each": audit}}})
    if updated.modified_count != 1:
        raise Conflict("This proposal has already been reviewed or changed.")
    return status


class Gate(TypedDict, total=False):
    proposal: dict
    decision: str
    outcome: str


def pause(state):
    return {"decision": interrupt(state["proposal"])}


def execute(state):
    return {"outcome": commit(Proposal.model_validate(state["proposal"]), state["decision"])}


def suspended(proposal):
    graph = StateGraph(Gate)
    graph.add_node("admin_review", pause)
    graph.add_node("execution", execute)
    graph.add_edge(START, "admin_review")
    graph.add_edge("admin_review", "execution")
    graph.add_edge("execution", END)
    flow = graph.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": str(proposal.id)}}
    flow.invoke({"proposal": proposal.model_dump(mode="json")}, config)
    return flow, config


def resume(proposal, review, checkpoint=None):
    flow, config = checkpoint or suspended(proposal)
    return flow.invoke(Command(resume=review.decision), config)["outcome"]


def public(record):
    return dict(proposal=record["proposal"], status=record["status"], audit=record["audit"],
                order_id=record.get("order", {}).get("_id"))
