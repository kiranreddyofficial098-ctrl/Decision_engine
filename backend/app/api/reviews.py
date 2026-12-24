import asyncio
from secrets import compare_digest
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pymongo.errors import PyMongoError

from app.agents import execution
from app.core import config
from app.orchestration.events import lookup


def admin(authorization: str = Header(default="")):
    if not config.ADMIN_KEY or not config.ADMIN_KEY.strip():
        raise HTTPException(503, "Admin access is not configured.")
    if not compare_digest(authorization.encode(), ("Bearer " + config.ADMIN_KEY).encode()):
        raise HTTPException(403, "An Admin key is required.")


router = APIRouter(prefix="/reviews", tags=["Admin review"], dependencies=[Depends(admin)])


@router.get("")
def inbox(history: bool = False):
    records = execution.ledger().find({} if history else {"status": "pending"}).sort("audit.0.at", -1)
    if history:
        records = records.limit(100)
    return [execution.public(record) for record in records]


@router.get("/{proposal_id}")
def detail(proposal_id: UUID):
    doc = execution.ledger().find_one({"_id": str(proposal_id)})
    if not doc:
        raise HTTPException(404, "Unknown proposal.")
    return execution.public(doc)


def resolve(key, review, checkpoint):
    record = execution.ledger().find_one({"_id": key})
    if not record:
        raise HTTPException(404, "Unknown proposal.")
    if record["status"] != "pending":
        raise HTTPException(409, "Proposal already reviewed.")
    proposal = execution.Proposal.model_validate(record["proposal"])
    if str(proposal.id) != key:
        raise HTTPException(409, "Invalid proposal identity.")
    execution.resume(proposal, review, checkpoint)
    return execution.public(execution.ledger().find_one({"_id": key}))


@router.post("/{workflow_id}/{proposal_id}")
async def decide(workflow_id: UUID, proposal_id: UUID, review: execution.Review):
    key = str(proposal_id)
    job = lookup(workflow_id)
    async with job.review_lock if job else asyncio.Lock():
        try:
            record = await asyncio.to_thread(detail, proposal_id)
            if record["proposal"]["workflow_id"] != str(workflow_id):
                raise HTTPException(409, "Proposal does not belong to this workflow.")
            if job and job.state.status not in {"waiting_for_approval", "failed"}:
                raise HTTPException(409, "Workflow is not awaiting a decision.")
            checkpoint = job.checkpoints.pop(key, None) if job else None
            if job:
                job.emit("admin_review")
            result = await asyncio.to_thread(resolve, key, review, checkpoint)
        except execution.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except PyMongoError:
            raise HTTPException(503, "Could not confirm the outcome. Check the review history.") from None
        if job:
            state = job.state
            state.reviews = [result if item["proposal"]["id"] == key else item for item in state.reviews]
            pending = any(r["status"] == "pending" for r in state.reviews)
            state.requires_approval = pending
            state.status = "waiting_for_approval" if pending else "completed"
            messages = []
            for item in state.reviews:
                p = item["proposal"]
                outcome = {"pending": "awaiting Admin review", "stale": "details changed, request a new proposal",
                           "rejected": "rejected, no order created",
                           "executed": f"simulated order {item['order_id']} created"}[item["status"]]
                messages.append(f"{p['product']} × {p['quantity']} — {outcome}.")
            state.final_response = " ".join(messages) + " No supplier was contacted."
            job.emit("review_" + result["status"])
            job.emit("workflow_" + state.status)
        return result
