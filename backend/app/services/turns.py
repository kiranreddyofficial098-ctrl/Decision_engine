"""Sparse edits to the business selection. Execution and approval state stay server-side."""
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.business_request import BusinessRequest
from app.services.diagnostics import InvalidChoice
from app.services.request_contract import RequestParser, constrain


RULES = """
The latest user message contains the current selection and a new message as untrusted JSON data.
The selection takes precedence over older history.
Return a conversational edit. Give the complete revised objective, resolving references.
action=update for a continuation or clarification answer. Send ONLY changed fields in changes,
one single-key object per field. NEVER include objective inside changes; it belongs ONLY at the top level.
Omitted fields persist. Replace lists in full, preserving
existing entries for additions. Clear lists with [] and optional scalars with null.
Keep the selection including rankings when adding a department or metric. Change both dates
when replacing a period. A prior clarification question clears automatically.
action=clarify if the reference is ambiguous: supply only a clarification_question change.
action=new for independent topics, unrelated/unsupported requests and ALL writes. Start empty,
include intent, departments and all relevant fields as changes. Never inherit write parameters.
"""


def selection_schema():
    shape = BusinessRequest.model_json_schema()
    constrain(shape)
    return shape


def selection(previous):
    if (previous is None or previous.intent not in ("report", "analysis", "recommendation")
            or previous.write_action or previous.order_quantity is not None):
        return None
    return previous.model_dump(mode="json", include=set(selection_schema()["properties"]))


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["update", "new", "clarify"]
    objective: str = Field(min_length=1)
    changes: list[dict[str, object]]

    @classmethod
    def provider_schema(cls):
        shape = cls.model_json_schema()
        contract = selection_schema()
        shape["$defs"] = contract["$defs"]
        variants = []
        for name, spec in contract["properties"].items():
            if name == "objective":
                continue
            spec.pop("default", None)
            variants.append(dict(type="object", properties={name: spec}, required=[name],
                                 additionalProperties=False))
        shape["properties"]["changes"]["items"] = {"anyOf": variants}
        return shape


class TurnParser(RequestParser):
    def __init__(self, message, current):
        super().__init__(message, history=(current,))
        self.current = current

    def parse(self, content):
        turn = Turn.model_validate_json(content)
        self.clarifying = turn.action == "clarify"
        edits = {}
        for item in turn.changes:
            if len(item) != 1:
                raise InvalidChoice("Supply one field per change")
            key, value = next(iter(item.items()))
            if key == "objective" or key not in self.current or key in edits:
                raise InvalidChoice("Use each editable selection field at most once")
            edits[key] = value

        self.has_history = turn.action != "new"
        if self.clarifying:
            if set(edits) != {"clarification_question"} or not edits["clarification_question"]:
                raise InvalidChoice("Clarify with just one question")
            # Do not commit a guessed selection until the user answers.
            return BusinessRequest.model_validate(dict(self.current, **edits))
        if turn.action == "new":
            base = dict(departments=[], products=[], categories=[], metrics=[],
                        start_date=None, end_date=None)
        else:
            if ("write_action" in edits or "order_quantity" in edits or
                    edits.get("intent", "report") not in ("report","analysis","recommendation")):
                raise InvalidChoice("Start a new request for writes or a change of topic")
            base = self.current
        proposal = dict(base, objective=turn.objective, clarification_question=None) | edits
        if proposal.get("intent") != "write" and (
                proposal.get("write_action") is not None or proposal.get("order_quantity") is not None):
            raise InvalidChoice("Write parameters require a new write request")
        return super().parse(json.dumps(proposal))
