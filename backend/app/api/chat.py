from fastapi import APIRouter, HTTPException, Response

from app.services.diagnostics import trace

from app.schemas.chat import ChatInput, ChatResponse
from app.services.conversation_service import ConversationConflict, ConversationMissing, chat
from app.services.llm_service import ProviderFailure

router = APIRouter(tags=["Chat"])


@router.post("/chat")
def interpret_request(payload: ChatInput, response: Response) -> ChatResponse:
    """Send a message to the selected provider for interpretation only. Reuse the returned conversation_id for follow-ups."""
    try:
        with trace() as identifier:
            response.headers["X-Trace-ID"] = identifier
            return chat(payload, reuse=True)
    except ConversationMissing:
        raise HTTPException(404, "Unknown or expired conversation. Start without an ID.") from None
    except ConversationConflict:
        raise HTTPException(409, "Conversation changed. Retry your message.") from None
    except ProviderFailure as exc:
        headers = {"X-Trace-ID": identifier}
        if exc.retry_after:
            headers["Retry-After"] = str(exc.retry_after)
        raise HTTPException(exc.status, str(exc), headers=headers) from None
