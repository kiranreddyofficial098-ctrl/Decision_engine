import re
from app.agents.dependencies import validate_links
from app.agents.workflows import REGISTRY
from graphlib import TopologicalSorter

from app.schemas.execution_plan import ExecutionPlan


def validate(plan: ExecutionPlan, registry, recommendation: bool):
    tasks = plan.tasks
    ids = {t.task_id for t in tasks}
    if not 1 <= len(tasks) <= 16 or len(ids) != len(tasks):
        raise ValueError("Invalid task count or duplicate IDs")
    by_agent = {t.agent: t.task_id for t in tasks}
    required = {a.name for a in registry.discover(list(registry.departments))}
    if not recommendation:
        required.remove("decision_agent")
    if set(by_agent) != required or len({(t.agent, t.capability) for t in tasks}) != len(tasks):
        raise ValueError("Unexpected or missing agents")
    research = {t.task_id for t in tasks
                if t.agent not in {"analysis_agent", "decision_agent", "response_agent"}}
    expected = {
        "analysis_agent": research,
        "decision_agent": {by_agent["analysis_agent"]},
        "response_agent": {by_agent.get("decision_agent", by_agent["analysis_agent"])},
    }
    for t in tasks:
        if not re.fullmatch(r"T[1-9][0-9]?", t.task_id):
            raise ValueError("Invalid task ID")
        cap = registry.resolve(t.agent, t.capability)
        if cap.permission != "read" or cap.handler is None:
            raise ValueError("Unavailable capability")
        payload = t.parameters.model_dump() if t.parameters else dict(instruction=t.instruction, upstream={})
        cap.input_schema.model_validate(payload)
        deps = set(t.depends_on)
        if len(deps) != len(t.depends_on) or not deps <= ids:
            raise ValueError("Invalid dependency")
        if t.agent in expected and t.input_mapping:
            raise ValueError("Shared tasks cannot remap inputs")
        if t.agent in expected and deps != expected[t.agent]:
            raise ValueError("Missing or unexpected dependencies")
        if t.task_id in research and not deps <= research:
            raise ValueError("Invalid research dependency")
    reads = [t for t in tasks if t.task_id in research]
    if plan.template:
        route = next((r for r in REGISTRY if r.name == plan.template), None)
        if not route or plan.methods != route.methods:
            raise ValueError("Unknown or inconsistent workflow template")
        registered = {(dept, name) for dept, names in (("sales", route.sales), ("inventory", route.inventory))
                      for name in names}
        actual = {(t.agent, t.capability) for t in reads}
        expected_tools = {(a.name, name) for a in registry.discover(list(registry.departments))
                          for dept, name in registered if dept == a.department}
        if actual != expected_tools or len(actual) != len(registered):
            raise ValueError("Unexpected template capabilities")
        names = {t.task_id: t.capability for t in reads}
        edges = {(names.get(m.source_task), m.source_field, t.capability, field)
                 for t in reads for field, m in t.input_mapping.items()}
        if edges != set(route.edges) or any(not t.parameters or (route.monthly and not t.parameters.monthly)
                                            for t in reads):
            raise ValueError("Invalid template bindings")
    elif plan.methods:
        raise ValueError("Dynamic plans cannot override template methods")
    validate_links(reads, {t.task_id: registry.resolve(t.agent, t.capability) for t in reads})
    TopologicalSorter({t.task_id: t.depends_on for t in tasks}).prepare()
