"""Build validated department reads from the interpreted request and registered tools."""
import asyncio
import re

from app.agents.exchange import STANDARD
from app.agents.dependencies import connect, validate_links
from app.agents.workflows import match_route
from app.agents.selection import choose
from app.agents.semantics import eligible, required_evidence, needs_supply
from app.services.llm_service import InvalidChoice
from app.schemas.execution_plan import ExecutionPlan, Task
from app.schemas.research import END, START, Query


async def propose(request, agents, emit=None):
    departments = [a for a in agents if a.department != "_shared"]
    route, choices = match_route(request, departments)
    if request.operations:
        from app.agents.operations import reads
        route = None
        needed = reads(request)
        choices = [[(c, "operation plan") for c in a.capabilities if c.name in needed] for a in departments]
        if {c.name for group in choices for c, _ in group} != needed:
            raise InvalidChoice("Missing operation evidence")
    if emit:
        emit("registered_workflow" if route else "dynamic_planning")
    if not route and not request.operations:
        choices = await asyncio.gather(*(choose(agent, request, emit) for agent in departments))
    tasks = []
    caps = {}
    for agent, selected in zip(departments, choices, strict=True):
        if not request.operations and not required_evidence(agent, request) <= {cap.name for cap, _ in selected}:
            raise InvalidChoice("Missing required evidence")
        for cap, mode in selected:
            if not eligible(cap, request):
                raise InvalidChoice(f"Ineligible capability {cap.name}")
            caps[f"T{len(tasks)+1}"] = cap
            rank = request.ranking_for(cap.ranking.entity) if cap.ranking and not request.operations else None
            static = {key: getattr(request, key) for key in cap.filters if key in STANDARD and hasattr(request, key)}
            if not request.operations and cap.name == "get_sales_history" and needs_supply(request) and request.ranking_for("product"):
                # The selector can be regional. Inventory demand is company-wide.
                static.pop("region", None)
            filters = {f.name: tuple(f.values) for f in request.filters if f.name in cap.filters}
            params = Query(ranking=rank, **static, filters=filters,
                           by_region=cap.name=="get_sales_history" and (any("region" in s.groups for s in request.operations)
                                      or bool(request.operations and request.ranking_for("region"))),
                           start_date=request.start_date or START, end_date=request.end_date or END,
                           monthly=bool(route and route.monthly) or request.monthly or bool(
                               re.search(r"growth|declin|trend", request.objective, re.I)))
            tasks.append(Task(task_id=f"T{len(tasks)+1}", agent=agent.name, capability=cap.name,
                              instruction=cap.description, parameters=params, selection=mode, depends_on=[]))

    if {f.name for f in request.filters} != {key for task in tasks for key in task.parameters.filters}:
        raise InvalidChoice("Selected tools cannot apply all requested filters")
    assigned = [t.parameters.ranking for t in tasks if t.parameters.ranking]
    if not request.operations and (len(assigned) != len(request.rankings) or set(assigned) != set(request.rankings)):
        raise InvalidChoice("Each requested ranking needs exactly one matching task")
    if request.operations:
        validate_links(tasks, caps)
    elif route:
        route.bind(tasks)
        validate_links(tasks, caps)
    else:
        tasks = await connect(request, tasks, caps, emit)
    dependencies = [task.task_id for task in tasks]
    for agent in agents:
        if agent.department == "_shared":
            tid = f"T{len(tasks)+1}"
            cap, = agent.capabilities
            tasks.append(Task(task_id=tid, agent=agent.name, capability=cap.name,
                              instruction=cap.description, selection="Python" if cap.name == "respond" else "hybrid",
                              depends_on=dependencies))
            dependencies = [tid]
    if route:
        return ExecutionPlan(tasks=tasks, template=route.name, description=route.description, methods=route.methods)
    return ExecutionPlan(tasks=tasks, operations=request.operations)
