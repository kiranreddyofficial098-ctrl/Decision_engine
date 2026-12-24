from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.business_request import BusinessRequest
from app.orchestration.state import WorkflowSummary


class ChatInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: UUID | None = None


class ChatResponse(BaseModel):
    conversation_id: UUID
    status: Literal["needs_clarification", "understood", "unsupported", "unrelated"]
    message: str
    request: BusinessRequest
    requires_clarification: bool
    requires_approval: bool
    executed: Literal[False] = False
    workflow: WorkflowSummary | None = None
