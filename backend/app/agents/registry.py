from app.agents.base import Agent, Capability
from app.agents.inventory_agent import inventory_agent
from app.agents.sales_agent import sales_agent


class AgentRegistry:
    """Register agents at startup. Capability names are scoped to an agent."""

    def __init__(self):
        self._agents: dict[str, Agent] = {}

    def register(self, agent: Agent):
        if agent.name in self._agents:
            raise ValueError(f"Duplicate agent: {agent.name}")
        entities = [c.ranking.entity for c in agent.capabilities
                    if c.ranking and c.permission == "read" and c.handler]
        if len(set(entities)) != len(entities) or set(entities) & self.rankers().keys():
            raise ValueError("Ranking entities need unique registered handlers")
        self._agents[agent.name] = agent

    @property
    def departments(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(a.department for a in self._agents.values()))

    def rankers(self):
        return {c.ranking.entity: (a.department, c) for a in self._agents.values()
                for c in a.capabilities if c.ranking and c.permission == "read" and c.handler}

    def ranking_help(self):
        return "; ".join(f"{entity} ({dept}): {', '.join(cap.ranking.metrics)}, max {cap.ranking.maximum}"
                         for entity, (dept, cap) in self.rankers().items())

    def describe(self) -> str:
        return "; ".join(f"{a.department}: {a.description}" for a in self._agents.values())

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
registry.register(sales_agent)
registry.register(inventory_agent)
