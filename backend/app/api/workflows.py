import asyncio
from uuid import UUID

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.orchestration.events import TERMINAL, lookup

router = APIRouter(prefix="/workflows", tags=["Research workflows"])


def require_job(workflow_id):
    job = lookup(workflow_id)
    if not job:
        raise HTTPException(404, "Unknown or expired workflow")
    return job


@router.get("/{workflow_id}")
async def status(workflow_id: UUID):
    return require_job(workflow_id).snapshot()


@router.post("/{workflow_id}/start")
async def start(workflow_id: UUID):
    job = require_job(workflow_id)
    job.start()
    return job.snapshot()


@router.post("/{workflow_id}/cancel")
async def cancel(workflow_id: UUID):
    job = require_job(workflow_id)
    job.cancel()
    return job.snapshot()


@router.websocket("/{workflow_id}/events")
async def events(socket: WebSocket, workflow_id: UUID):
    job = lookup(workflow_id)
    if not job:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        while True:
            changed = job.changed
            snapshot = job.snapshot()
            await socket.send_json(snapshot)
            if snapshot["status"] in TERMINAL:
                await socket.close()
                return
            try:
                await asyncio.wait_for(changed.wait(), timeout=30)
            except TimeoutError:
                if job.state.status == "pending":
                    await socket.close()
                    return
    except WebSocketDisconnect:
        return
