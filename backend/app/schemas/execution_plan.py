from pydantic import BaseModel, ConfigDict, Field
from app.schemas.research import Query
from app.schemas.operations import OperationStep


class InputMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_task: str
    source_field: str


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    task_id: str
    agent: str
    capability: str
    instruction: str
    depends_on: list[str]
    input_mapping: dict[str, InputMapping] = Field(default_factory=dict)
    parameters: Query | None = None
    selection: str = "simulation"


class ExecutionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[Task]
    operations: list[OperationStep] = Field(default_factory=list)
    template: str | None = None
    description: str = "Dynamic plan"
    methods: tuple[str, ...] = ()
