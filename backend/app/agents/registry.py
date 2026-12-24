from app.agents.base import Agent, Capability
from app.agents.catalog import DEPARTMENTS
from app.agents.exchange import STANDARD


class AgentRegistry:
    """Register agents at startup. Capability names are scoped to an agent."""

    def __init__(self):
        self._agents: dict[str, Agent] = {}

    def register(self, agent: Agent):
        if agent.name in self._agents:
            raise ValueError(f"Duplicate agent: {agent.name}")
        existing = {c.name for a in self._agents.values() for c in a.capabilities if c.summarize}
        all_names = {c.name for a in self._agents.values() for c in a.capabilities}
        for cap in agent.capabilities:
            if cap.name in existing or (cap.summarize and cap.name in all_names):
                raise ValueError("Custom summary tools must have unique names")
            if cap.outputs and "rows" not in cap.output_schema.model_fields:
                raise ValueError("Exported identifiers require a rows output")
        entities = [c.ranking.entity for c in agent.capabilities
                    if c.ranking and c.permission == "read" and c.handler]
        if len(set(entities)) != len(entities) or set(entities) & self.rankers().keys():
            raise ValueError("Ranking entities need unique registered handlers")
        keys = [key for cap in agent.capabilities for key in cap.measures]
        if len(set(keys)) != len(keys) or set(keys).intersection(self.measures()):
            raise ValueError("Condition metrics must have unique owners")
        if any(c.measures and (not c.handler or c.summarize or c.permission != "read") for c in agent.capabilities):
            raise ValueError("Condition metrics require a read handler")
        self._agents[agent.name] = agent

    def measures(self):
        return {key: measure for agent in self._agents.values() for cap in agent.capabilities
                for key, measure in cap.measures.items()}

    @property
    def departments(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(a.department for a in self._agents.values()))

    def rankers(self):
        return {c.ranking.entity: (a.department, c) for a in self._agents.values()
                for c in a.capabilities if c.ranking and c.permission == "read" and c.handler}

    def ranking_help(self):
        return "; ".join(f"{entity} ({dept}): {', '.join(cap.ranking.metrics)}, max {cap.ranking.maximum}"
                         + (f", default {cap.ranking.default_metric}" if cap.ranking.default_metric else "")
                         + (f", per {', '.join(cap.ranking.groups)}" if cap.ranking.groups else "")
                         for entity, (dept, cap) in self.rankers().items())

    def describe(self) -> str:
        return "; ".join(f"{a.department}: {a.description} {a.guidance}".strip()
                         for a in self._agents.values())

    def filters(self, departments):
        return {field for agent in self.discover(departments) for cap in agent.capabilities
                if cap.permission == "read" and cap.handler for field in cap.filters if field not in STANDARD}

    def discover(self, departments: list[str]) -> list[Agent]:
        unknown = set(departments).difference(self.departments)
        if unknown:
            raise ValueError(f"Unknown departments: {sorted(unknown)}")
        return [a for a in self._agents.values() if a.department in departments]

    def resolve(self, agent_name: str, capability: str) -> Capability:
        for item in self._agents[agent_name].capabilities:
            if item.name == capability:
                return item
        raise KeyError((agent_name, capability))



registry = AgentRegistry()
for department_agent in DEPARTMENTS:
    registry.register(department_agent)
