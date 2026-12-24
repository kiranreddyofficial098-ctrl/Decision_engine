from typing import Literal
from uuid import UUID, uuid4
from app.services.providers import Provider, mode

from pydantic import BaseModel, Field

from app.schemas.business_request import BusinessRequest
from app.schemas.execution_plan import ExecutionPlan


class WorkflowSummary(BaseModel):
    provider: Provider = Field(default_factory=mode.get)
    workflow_id: UUID = Field(default_factory=uuid4)
    status: Literal["pending", "planning", "running", "waiting_for_approval",
                    "completed", "failed", "cancelled"] = "pending"
    requires_approval: bool
    # Only capabilities with a bound read handler are available to future planning.
    available_capabilities: dict[str, list[str]] = Field(default_factory=dict)


class WorkflowState(WorkflowSummary):
    plan: ExecutionPlan | None = None
    conversation_id: UUID
    latest_message: str
    business_request: BusinessRequest
    task_results: dict[str, dict] = Field(default_factory=dict)
    reviews: list[dict] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    final_response: str | None = None
