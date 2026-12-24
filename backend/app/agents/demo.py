"""Assemble the workflow registry with live agents or isolated test doubles."""
from time import sleep
from typing import Literal

from pydantic import Field

from app.agents.base import Agent, Capability, Contract
from app.agents.registry import AgentRegistry


class DemoResult(Contract):
    simulated: Literal[True]
    stage: str
    received_from: tuple[str, ...]


class DemoInput(Contract):
    instruction: str = Field(min_length=1, max_length=500)
    upstream: dict[str, dict]


def simulate(stage):
    def run(payload):
        # Simulate tool latency so overlapping tasks can be inspected in the UI.
        sleep(0.8)
        return DemoResult(simulated=True, stage=stage, received_from=tuple(payload.upstream))
    return run


def demo_registry(departments, *, live=False, request=None, emit=None):
    agents = AgentRegistry()

    def add(name, department, description, capability):
        agents.register(Agent(name=name, department=department, description=description,
                              capabilities=(Capability(name=capability, description=description, input_schema=DemoInput,
                                                       output_schema=DemoResult,
                                                       handler=simulate(name)),)))

    for agent in departments:
        if live:
            agents.register(agent)
        else:
            add(agent.name, agent.department, agent.description, "simulate_research")
    if live and request is not None:
        from app.agents.insights import register_shared
        register_shared(agents, request, emit)
    else:
        add("analysis_agent", "_shared", "Compare research outputs", "simulate_analysis")
        add("decision_agent", "_shared", "Consider alternatives", "simulate_recommendation")
        add("response_agent", "_shared", "Response preview (simulated)", "simulate_response")
    return agents
