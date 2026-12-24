import asyncio
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx

from app.agents.demo import demo_registry
from app.agents.registry import registry
from app.main import app
from app.orchestration.events import Job, remember
from app.orchestration.graph import initialize_workflow
from app.orchestration.orchestrator import dispatch, orchestrate
from app.orchestration.plan_validator import validate
from app.schemas.business_request import BusinessRequest
from app.schemas.execution_plan import ExecutionPlan, Task


def workflow(intent="analysis"):
    request = BusinessRequest(intent=intent, objective="Compare sales and inventory",
                              departments=["sales", "inventory"], metrics=[], products=[],
                              categories=[], start_date=None, end_date=None, clarification_question=None)
    return initialize_workflow(uuid4(), request.objective, request)


def plan():
    return ExecutionPlan(tasks=[
        Task(task_id=f"T{i}", agent=agent + "_agent", capability="simulate_" + action,
             instruction="Test " + agent, depends_on=deps)
        for i, (agent, action, deps) in enumerate([
            ("sales", "research", []), ("inventory", "research", []),
            ("analysis", "analysis", ["T1", "T2"]), ("response", "response", ["T3"])
        ], 1)
    ])


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.agents = demo_registry(registry.discover(["sales", "inventory"]))
        self.events = []

    def emit(self, name, tid=None, **kwargs):
        self.events.append((name, tid))

    def test_reject_malformed_plans(self):
        for change in [dict(task_id="T2"), dict(depends_on=["T9"]), dict(depends_on=["T1"]),
                       dict(agent="unregistered"), dict(capability="write"), dict(instruction=""),
                       dict(depends_on=["T2", "T2"])]:
            proposal = plan()
            proposal.tasks[0] = proposal.tasks[0].model_copy(update=change)
            with self.subTest(change=change), self.assertRaises((ValueError, KeyError)):
                validate(proposal, self.agents, False)

    async def test_parallel_and_dependency_outputs(self):
        output = await orchestrate(workflow(), self.emit, AsyncMock(return_value=plan()), test_agents=self.agents)
        self.assertEqual(output["status"], "completed")
        self.assertLess(self.events.index(("task_started", "T2")),
                        self.events.index(("task_completed", "T1")))
        self.assertEqual(output["task_results"]["T3"]["received_from"], ["T1", "T2"])

    async def test_retry_and_skip_descendants(self):
        with patch("app.agents.demo.sleep", side_effect=[ConnectionError(), None, None, None, None]):
            result = await dispatch(plan().tasks, self.agents, self.emit)
        self.assertEqual(len(result), 4)
        self.assertIn("task_retry", [name for name, _ in self.events])
        with patch("app.agents.demo.sleep", side_effect=ValueError()):
            output = await orchestrate(workflow(), self.emit, AsyncMock(return_value=plan()), test_agents=self.agents)
        self.assertEqual(output["status"], "failed")
        self.assertIn(("task_skipped", "T4"), self.events)

    async def test_deterministic_invalid_plan_is_not_retried(self):
        bad = plan()
        bad.tasks.pop()
        planner = AsyncMock(side_effect=[bad, plan()])
        with self.assertRaises(ValueError):
            await orchestrate(workflow(), self.emit, planner, test_agents=self.agents)
        self.assertEqual(planner.await_count, 1)
        self.assertNotIn(("plan_retry", None), self.events)

    async def test_write_held(self):
        job = Job(workflow("write"))
        job.start()
        await job.runner
        self.assertEqual(job.state.status, "failed")
        self.assertFalse(job.state.reviews)
        self.assertIsNone(job.state.plan)
        self.assertFalse(job.state.task_results)

    async def test_http_cancel_and_idempotent_start(self):
        state = workflow()
        remember(state)
        path = f"/workflows/{state.workflow_id}"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            self.assertEqual((await client.get(path)).json()["status"], "pending")
            async def slow(*args):
                await asyncio.sleep(15)
            with patch("app.orchestration.events.orchestrate", slow):
                await client.post(path + "/start")
                again = (await client.post(path + "/start")).json()
                self.assertEqual(len(again["events"]), 1)
                await client.post(path + "/cancel")
                self.assertEqual((await client.get(path)).json()["status"], "cancelled")
                self.assertEqual((await client.get(f"/workflows/{uuid4()}")).status_code, 404)

