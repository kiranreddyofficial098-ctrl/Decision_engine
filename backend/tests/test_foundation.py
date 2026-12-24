from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from pydantic import ValidationError

from app.agents.base import Agent, Capability, Contract
from app.agents.registry import AgentRegistry, registry
from app.orchestration.graph import build_graph, initialize_workflow
from app.orchestration.state import WorkflowState
from app.schemas.business_request import BusinessRequest


class Query(Contract):
    team: str


class Result(Contract):
    count: int


def request(**changes):
    data = dict(intent="report", objective="Check totals", departments=["sales", "inventory"],
                metrics=[], products=[], categories=[], start_date=None, end_date=None,
                clarification_question=None)
    return BusinessRequest.model_validate(data | changes)


class FoundationTests(TestCase):
    def setUp(self):
        self.handler = Mock(return_value={"count": 3})
        self.cap = Capability(name="attendance", input_schema=Query,
                              output_schema=Result, handler=self.handler)
        self.agent = Agent(name="hr_agent", department="hr", description="attendance",
                           capabilities=(self.cap,))
        self.agents = AgentRegistry()
        self.agents.register(self.agent)

    def test_new_department(self):
        with patch("app.schemas.business_request.registry", self.agents):
            state = WorkflowState(conversation_id=uuid4(), latest_message="Attendance",
                                  business_request=request(departments=["hr"]), requires_approval=False)
            result = build_graph(self.agents).invoke(state.model_dump())
        self.assertEqual(result["available_capabilities"], {"hr_agent": ["attendance"]})
        self.handler.assert_not_called()
        self.assertNotIn("hr", registry.departments)

    def test_unique_workflow_per_request(self):
        cid = uuid4()
        first = initialize_workflow(cid, "Check totals", request())
        second = initialize_workflow(cid, "Check totals", request())
        self.assertEqual(first.conversation_id, second.conversation_id)
        self.assertNotEqual(first.workflow_id, second.workflow_id)
        self.assertIn("get_stock_levels", first.available_capabilities["inventory_agent"])
        self.assertIn("get_sales_history", first.available_capabilities["sales_agent"])
        first.errors.append("test")
        self.assertFalse(second.errors)

    def test_reject_incomplete_request(self):
        with self.assertRaises(ValueError):
            initialize_workflow(uuid4(), "Sales", request(clarification_question="Which period?"))

    def test_duplicate_registration(self):
        with self.assertRaises(ValueError):
            self.agents.register(self.agent)
        with self.assertRaises(ValidationError):
            Agent(name="bad", department="hr", description="test", capabilities=(self.cap, self.cap))

    def test_unknown_capability(self):
        with self.assertRaises(KeyError):
            self.agents.resolve("hr_agent", "payroll")

    def test_contracts(self):
        cap = self.agents.resolve("hr_agent", "attendance")
        with self.assertRaises(ValidationError):
            cap.invoke({"team": ""})
        self.handler.assert_not_called()
        self.assertEqual(cap.invoke({"team": "A"}), Result(count=3))
        self.handler.return_value = {"wrong": 42}
        with self.assertRaises(ValidationError):
            cap.invoke({"team": "A"})

    def test_unavailable_and_write_handlers(self):
        with self.assertRaises(NotImplementedError):
            self.cap.model_copy(update={"handler": None}).invoke({})
        with self.assertRaises(PermissionError):
            self.cap.model_copy(update={"permission": "write"}).invoke({"team": "A"})
        self.handler.assert_not_called()
