import asyncio
import logging
from inspect import iscoroutinefunction
from pymongo.errors import ConnectionFailure
from app.schemas.research import FilterError, Table

from langgraph.graph import END, START, StateGraph

from app.agents.demo import demo_registry
from app.agents.exchange import ROW_FIELDS
from app.agents.planning_agent import propose
from app.agents.registry import registry
from app.orchestration.plan_validator import validate
from app.orchestration.state import WorkflowState

log = logging.getLogger(__name__)


def resolve_inputs(task, upstream):
    if not task.parameters:
        return dict(instruction=task.instruction, upstream=upstream)
    payload = task.parameters.model_dump()
    for field, mapping in task.input_mapping.items():
        attribute = ROW_FIELDS.get((mapping.source_field, field))
        if not attribute:
            raise FilterError("Unsupported product mapping.")
        table = Table.model_validate(upstream[mapping.source_task])
        if table.truncated or any(not getattr(row, attribute) for row in table.rows):
            raise FilterError("Incomplete product selection. Narrow the source query.")
        ids = tuple(dict.fromkeys(getattr(row, attribute) for row in table.rows))
        if not ids:
            return None
        payload[field] = ids
    return payload


async def dispatch(tasks, agents, emit, errors=None, *, methods=()):
    """Each task waits only for its declared predecessors."""
    names = {t.task_id: t.capability for t in tasks}
    product_sources = {t.task_id: t.input_mapping["products"].source_task
                       for t in tasks if "products" in t.input_mapping}
    futures = {}
    results = {}

    async def run(task):
        tid = task.task_id
        upstream = {key: await futures[key] for key in task.depends_on}
        if any(value is None for value in upstream.values()):
            emit("task_skipped", tid)
            return None
        cap = agents.resolve(task.agent, task.capability)
        for attempt in range(2):
            emit("task_started" if not attempt else "task_retry", tid)
            try:
                payload = resolve_inputs(task, upstream)
                if payload is None:
                    results[tid] = Table(rows=(), scope="No matching upstream products").model_dump(mode="json")
                    emit("task_empty", tid, result=results[tid])
                    return results[tid]
                if task.input_mapping:
                    emit("task_mapped", tid)
                if iscoroutinefunction(cap.handler):
                    if cap.permission != "read":
                        raise PermissionError("Business writes are disabled")
                    payload["tools"] = {key: names[key] for key in upstream}
                    if task.agent == "analysis_agent":
                        payload["product_sources"] = product_sources
                        payload["template_methods"] = methods
                    data = cap.input_schema.model_validate(payload)
                    value = cap.output_schema.model_validate(await cap.handler(data))
                else:
                    value = await asyncio.wait_for(asyncio.to_thread(cap.invoke, payload), 5)
                results[tid] = value.model_dump(mode="json", exclude_none=True)
                emit("task_completed", tid, result=results[tid])
                return results[tid]
            except (TimeoutError, ConnectionError, ConnectionFailure):
                if not attempt and not iscoroutinefunction(cap.handler):
                    continue
            except FilterError as exc:
                if errors is not None:
                    errors.append(f"{tid}: {exc}")
            except Exception as exc:
                if errors is not None:
                    errors.append(f"{tid}: Research failed ({type(exc).__name__}).")
                log.warning("Task %s failed (%s)", tid, type(exc).__name__)
            emit("task_failed", tid)
            return None

    async with asyncio.TaskGroup() as group:
        for task in tasks:
            futures[task.task_id] = group.create_task(run(task))
    return results


async def orchestrate(state, emit, planner=propose, *, test_agents=None):
    request = state.business_request
    if state.requires_approval or request.intent == "write":
        return {"status": "waiting_for_approval", "requires_approval": True,
                "final_response": "No changes made. I can only propose a simulated purchase order for an exact product and quantity."}
    agents = test_agents or demo_registry(registry.discover(request.departments), live=True,
                                          request=request, emit=emit)
    candidates = agents.discover(list(agents.departments))
    recommend = request.intent == "recommendation"
    if not recommend:
        candidates = [a for a in candidates if a.name != "decision_agent"]

    async def plan(current):
        emit("planning_started")
        proposal = await planner(current.business_request, candidates, emit=emit)
        emit("plan_created")
        validate(proposal, agents, recommend)
        emit("plan_validated", plan=proposal)
        return {"plan": proposal, "status": "running"}

    async def execute(current):
        errors = []
        results = await dispatch(current.plan.tasks, agents, emit, errors, methods=current.plan.methods)
        failed = len(results) != len(current.plan.tasks)
        partial = any(t.selection.startswith("rate-limited") for t in current.plan.tasks)
        summary = "Partial research due to Groq rate limits." if partial else "Research complete."
        if any(v.get("scope") == "No matching upstream products" for v in results.values()):
            summary += " Dependent queries with no matching products were skipped."
        answer = next((v["message"] for v in results.values() if "message" in v), None)
        if answer:
            summary = ("Partial research due to Groq rate limits. " if partial else "") + answer
        return {"task_results": results, "status": "failed" if failed else "completed",
                "errors": errors or (["Some tasks failed. Check MongoDB connectivity."] if failed else []),
                "final_response": "Workflow incomplete." if failed else
                summary}

    graph = StateGraph(WorkflowState)
    graph.add_node("plan", plan)
    graph.add_node("dispatch", execute)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "dispatch")
    graph.add_edge("dispatch", END)
    return await graph.compile().ainvoke(state.model_dump())
