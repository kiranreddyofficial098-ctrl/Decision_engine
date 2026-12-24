from langgraph.graph import END, START, StateGraph

from app.agents.registry import AgentRegistry, registry
from app.orchestration.state import WorkflowState


def build_graph(agents: AgentRegistry):
    def discover(state: WorkflowState):
        request = state.business_request
        if request.clarification_question or request.intent in {"unsupported", "unrelated"}:
            raise ValueError("Resolve the business objective before starting a workflow")
        return {
            "requires_approval": state.requires_approval or request.intent == "write",
            "available_capabilities": {
                agent.name: [c.name for c in agent.capabilities
                             if c.handler is not None and c.permission == "read"]
                for agent in agents.discover(request.departments)
            },
        }

    graph = StateGraph(WorkflowState)
    graph.add_node("discover", discover)
    graph.add_edge(START, "discover")
    graph.add_edge("discover", END)
    return graph.compile()


foundation = build_graph(registry)


def initialize_workflow(conversation_id, message, request) -> WorkflowState:
    initial = WorkflowState(conversation_id=conversation_id, latest_message=message,
                            business_request=request, requires_approval=request.intent == "write")
    return WorkflowState.model_validate(foundation.invoke(initial.model_dump(mode="python")))
