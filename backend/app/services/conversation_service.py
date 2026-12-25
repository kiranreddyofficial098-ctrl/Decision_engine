"""Bounded, process-local chat history. Do not hold the lock during inference."""
from threading import Lock
from time import monotonic
from uuid import uuid4

from app.schemas.chat import ChatInput, ChatResponse
from app.agents.registry import registry
from app.orchestration.graph import initialize_workflow
from app.orchestration.events import remember
from app.orchestration.state import WorkflowSummary
from app.services.llm_service import understand
from app.agents.catalogue_views import browse
from app.services.followups import resolve_followup
from app.services.providers import using

_sessions = {}
_lock = Lock()


class ConversationConflict(Exception):
    pass


class ConversationMissing(Exception):
    pass


def chat(payload: ChatInput, *, reuse=False) -> ChatResponse:
    with using(payload.provider):
        return _chat(payload, reuse)


def _chat(payload, reuse):
    cid = payload.conversation_id or uuid4()
    with _lock:
        cutoff = monotonic() - 1800
        for key in list(_sessions):
            if _sessions[key][0] < cutoff:
                del _sessions[key]
        previous = _sessions.get(cid)
        if payload.conversation_id and not previous:
            raise ConversationMissing
        if previous and previous[2] != payload.provider:
            raise ConversationConflict
        history = previous[1] if previous else []

    request = browse(payload.message) or resolve_followup(payload.message, previous[3] if previous else None)
    if request is None:
        request = understand(payload.message, history, reuse=reuse, previous=previous[3] if previous else None)
    if request.intent == "write" and request.write_action == "purchase_order":
        if len(request.products) != 1 or not request.order_quantity or request.order_quantity < 1:
            request.clarification_question = "Which single product and how many units should I propose? Use a product ID or full model name."
    question = request.clarification_question
    approval = request.intent == "write"
    if question:
        status, reply = "needs_clarification", question
    elif request.intent == "unsupported":
        status = "unsupported"
        reply = "Supported departments: " + ", ".join(registry.departments) + "."
    elif request.intent == "unrelated":
        status, reply = "unrelated", "Please ask about " + " or ".join(registry.departments) + "."
    else:
        status = "understood"
        reply = f"Understood: {request.objective.rstrip('.')}."
        if approval:
            reply += " Business changes require human approval."

    workflow = None
    if status == "understood":
        state = initialize_workflow(cid, payload.message, request)
        workflow = WorkflowSummary.model_validate(state.model_dump())
    response = ChatResponse(provider=payload.provider, conversation_id=cid, status=status, request=request, message=reply,
                            workflow=workflow,
                            requires_clarification=bool(question), requires_approval=approval)
    turns = history + [("human", payload.message), ("ai", reply)]
    with _lock:
        if _sessions.get(cid) is not previous:
            raise ConversationConflict
        if workflow:
            remember(state)
        if len(_sessions) >= 256 and not previous:
            del _sessions[min(_sessions, key=lambda k: _sessions[k][0])]
        context = request.model_copy(deep=True) if status in ("understood","needs_clarification") else None
        _sessions[cid] = (monotonic(), turns[-12:], payload.provider, context)
    return response
