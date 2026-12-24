"""Build validated department reads from the interpreted request and registered tools."""
import asyncio
import re

from app.agents.dependencies import connect, validate_links
from app.agents.workflows import match_route
from app.agents.selection import choose
from app.services.llm_service import InvalidChoice
from app.schemas.execution_plan import ExecutionPlan, Task
from app.schemas.research import END, START, Query


async def propose(request, agents, emit=None):
    departments = [a for a in agents if a.department != "_shared"]
    route, choices = match_route(request, departments)
    if emit:
        emit("registered_workflow" if route else "dynamic_planning")
    if not route:
        choices = await asyncio.gather(*(choose(agent, request, emit) for agent in departments))
    tasks = []
    caps = {}
    for agent, selected in zip(departments, choices, strict=True):
        for cap, mode in selected:
            caps[f"T{len(tasks)+1}"] = cap
            rank = request.ranking_for(cap.ranking.entity) if cap.ranking else None
            params = Query(ranking=rank,
                           products=request.products, categories=request.categories,
                           start_date=request.start_date or START, end_date=request.end_date or END,
                           monthly=bool(route and route.monthly) or request.monthly or bool(re.search(r"growth|declin|trend", request.objective, re.I)),
                           supplier=request.supplier,
                           region=request.region if agent.department == "sales" else None,
                           customer=request.customer if agent.department == "sales" else None)
            tasks.append(Task(task_id=f"T{len(tasks)+1}", agent=agent.name, capability=cap.name,
                              instruction=cap.description, parameters=params, selection=mode, depends_on=[]))

    assigned = [t.parameters.ranking for t in tasks if t.parameters.ranking]
    if len(assigned) != len(request.rankings) or set(assigned) != set(request.rankings):
        raise InvalidChoice("Each requested ranking needs exactly one matching task")
    if route:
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
    return ExecutionPlan(tasks=tasks)
