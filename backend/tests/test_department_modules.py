"""Exercise new departments through request understanding, LangGraph and the final answer."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from app.agents.base import Agent, Capability, Contract
from app.agents.registry import registry
from app.orchestration.graph import initialize_workflow
from app.orchestration.orchestrator import orchestrate
from app.schemas.business_request import BusinessRequest
from app.schemas.ranking import RankingContract
from app.schemas.research import Query
from app.services.llm_service import build_chain, understand


class Team(Contract):
    team_id: str
    attendance: int


class Teams(Contract):
    rows: list[Team]


class Training(Contract):
    courses: int


class DepartmentModules(unittest.IsolatedAsyncioTestCase):
    def test_provider_schema_tracks_department(self):
        from app.services.request_contract import constrain
        shape = BusinessRequest.model_json_schema()
        constrain(shape)
        defs = shape["$defs"]
        self.assertIn("office", defs["DepartmentFilter"]["properties"]["name"]["enum"])
        self.assertIn("team", defs["Ranking"]["properties"]["entity"]["enum"])
        self.assertIn("attendance", defs["Ranking"]["properties"]["metric"]["enum"])

    def setUp(self):
        self.addCleanup(build_chain.cache_clear)
        build_chain.cache_clear()
        scope = patch.dict(registry._agents)
        scope.start()
        self.addCleanup(scope.stop)
        self.calls = []

        def teams(query):
            self.calls.append(query.filters)
            return Teams(rows=[Team(team_id="T-East", attendance=12)])

        async def training(query):
            self.calls.append(query.filters)
            return Training(courses=7)

        self.source = Capability(name="attendance", pattern="attendance", filters=("office",),
            input_schema=Query, output_schema=Teams, handler=teams, outputs={"team_ids": "team_id"},
            ranking=RankingContract(entity="team", metrics={"attendance": "attendance"},
                                    identity="team_id", maximum=5),
            summarize=lambda data: [(r.team_id, {"attendance": r.attendance}) for r in data.rows])
        self.consumer = Capability(name="courses", pattern="courses", input_schema=Query,
            output_schema=Training, handler=training, inputs={"teams": "team_id"}, requires_inputs=("teams",),
            summarize=lambda data: [("Training", {"courses": data.courses})])
        for dept, cap in [("hr", self.source), ("learning", self.consumer)]:
            registry.register(Agent(name=dept+"_agent", department=dept, description=dept,
                                    capabilities=(cap,)))
        self.text = "Show courses for the team with highest attendance at the Pune office"
        self.fields = dict(intent="report", departments=["hr", "learning"], objective=self.text,
            filters=[dict(name="office", values=["Pune"])], products=[], categories=[],
            rankings=[dict(entity="team", metric="attendance", direction="descending", limit=1)],
            requires_dependency_planning=True, metrics=[], start_date=None, end_date=None,
            clarification_question=None)

    async def test_complete_workflow(self):
        req = BusinessRequest(**self.fields)
        prompts = []
        def model(prompt):
            prompts.append(prompt.to_string())
            return SimpleNamespace(content=req.model_dump_json())
        with patch("app.services.llm_service.structured_model", return_value=RunnableLambda(model)):
            parsed = understand(self.text, [])
        self.assertIn("office", prompts[0])
        self.assertIn("team (hr)", prompts[0])
        state = initialize_workflow(uuid4(), self.text, parsed)
        events = []
        with patch("app.agents.dependencies.structured_model", side_effect=AssertionError):
            result = await orchestrate(state, lambda event,*a,**kw: events.append(event))
        self.assertEqual(result["status"], "completed", result.get("errors"))
        self.assertIn("task_mapped", events)
        self.assertEqual(self.calls, [{"office": ("Pune",)}, {"teams": ("T-East",)}])
        self.assertIn("attendance 12", result["final_response"])
        self.assertIn("courses 7", result["final_response"])

    async def test_filter_feedback_is_local(self):
        from app.agents.selection import choose
        other = Capability(name="staff", pattern="staff", input_schema=Query, output_schema=Teams, handler=self.source.handler)
        agent = Agent(name="hr_agent", department="hr", description="HR", capabilities=(other, self.source))
        req = BusinessRequest(**dict(self.fields, rankings=[], objective="Compare staff and attendance"))
        prompts = []
        def answer(prompt):
            prompts.append(prompt.to_string())
            choice = "staff" if len(prompts) == 1 else "attendance"
            return SimpleNamespace(content='{"tools":["' + choice + '"]}')
        with patch("app.agents.selection.structured_model", return_value=RunnableLambda(answer)):
            selected = await choose(agent, req)
        self.assertEqual(selected[0][0].name, "attendance")
        self.assertEqual(len(prompts), 2)
        self.assertIn('{"tools":["staff"]}', prompts[1])
        self.assertIn("supporting these filters: ['office']", prompts[1])
        self.assertFalse(self.calls)

    async def test_eligibility_and_required_evidence(self):
        from app.agents.selection import choose
        from app.services.llm_service import InvalidChoice
        cap = self.source.model_copy(update={"requires_filters": ("office",), "intents": ("report",),
                                             "required_for": ("attendance",)})
        agent = Agent(name="hr_agent", department="hr", description="HR", capabilities=(cap,))
        req = BusinessRequest(**dict(self.fields, rankings=[], metrics=["attendance"], objective="Report totals"))
        with patch("app.agents.selection.structured_model", side_effect=AssertionError):
            self.assertEqual(await choose(agent, req), [(cap, "direct")])
            for change in ({"filters": []}, {"intent": "analysis"}):
                with self.assertRaises(InvalidChoice):
                    await choose(agent, req.model_copy(update=change))
        with self.assertRaises(ValueError):
            self.consumer.invoke({})
        self.assertFalse(self.calls)

    def test_reject_unregistered_and_misrouted_filters(self):
        for filters in [[dict(name="arbitrary", values=["1"])], self.fields["filters"] * 2]:
            with self.assertRaises(ValidationError):
                BusinessRequest(**dict(self.fields, filters=filters))
        with self.assertRaises(ValueError):
            self.source.invoke({"filters": {"teams": ["X"]}})
        self.assertEqual(self.calls, [])
