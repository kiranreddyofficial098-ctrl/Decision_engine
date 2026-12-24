from fastapi import APIRouter, HTTPException

from app.schemas.chat import ChatInput, ChatResponse
from app.services.conversation_service import ConversationConflict, ConversationMissing, chat
from app.services.llm_service import ProviderFailure

router = APIRouter(tags=["Chat"])


@router.post("/chat")
def interpret_request(payload: ChatInput) -> ChatResponse:
    """Send a message to Groq for interpretation only. Reuse the returned conversation_id for follow-ups."""
    try:
        return chat(payload)
    except ConversationMissing:
        raise HTTPException(404, "Unknown or expired conversation. Start without an ID.") from None
    except ConversationConflict:
        raise HTTPException(409, "Conversation changed. Retry your message.") from None
    except ProviderFailure as exc:
        raise HTTPException(exc.status, str(exc)) from None
