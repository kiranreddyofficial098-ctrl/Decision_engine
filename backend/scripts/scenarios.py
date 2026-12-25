"""Run only the fixed public scenarios. Never approve or dispatch a write."""
import argparse
import asyncio
import json
from unittest.mock import patch

from app.orchestration.orchestrator import orchestrate
from app.schemas.chat import ChatInput
from app.services.conversation_service import chat, _sessions
from app.core import config
from scripts.scenario_fixtures import CASES, fixtures
from types import SimpleNamespace
import groq

async def execute(req, state):
    if req.clarification_question:
        return {"status":"clarify", "message":req.clarification_question}
    if req.intent in ("unsupported", "unrelated"):
        return {"status":req.intent}
    result = await orchestrate(state, lambda *a, **kw: None)
    return dict(status=result["status"], errors=result.get("errors"), message=result.get("final_response"),
                tables=result.get("task_results", {}))


async def replay(key, message, cid=None):
    with patch.object(config, "GROQ_API_KEY", "offline"), patch("app.services.llm_service.build_chain") as model, \
         patch("app.services.conversation_service.remember") as remember, \
         patch("app.services.llm_service.ChatGroq", side_effect=AssertionError("AI routing requested")), \
         patch("app.agents.insights.ask", side_effect=groq.GroqError("Offline evaluation")):
        def simulate(inputs):
            data = fixtures()[key]
            if model.call_args.kwargs.get("incremental"):
                fields = json.loads(inputs["message"])["selection"]
                data = dict(action="new", objective=data["objective"],
                            changes=[{k:v} for k,v in data.items() if k in fields and k != "objective"])
            return SimpleNamespace(content=json.dumps(data))
        model.return_value.invoke.side_effect = simulate
        reply = chat(ChatInput(message=message,conversation_id=cid))
        history = (model.return_value.invoke.call_args.args[0]["history"] if model.return_value.invoke.called
                   else _sessions[reply.conversation_id][1][:-2])
        if (cid is None) != (not history) or (cid and cid != reply.conversation_id):
            raise AssertionError("Chat context was not preserved")
        number, turn = map(int, key.split("."))
        if [text for role, text in history if role == "human"] != CASES[number-1].split("|")[:turn-1]:
            raise AssertionError("Incorrect prior turns")
        state = remember.call_args.args[0] if remember.called else None
        result = await execute(reply.request, state)
        return reply, result


async def run(ids):
    for number in ids:
        cid = None
        for turn, message in enumerate(CASES[number-1].split("|"), 1):
            key = f"{number:02}.{turn}"
            reply, result = await replay(key, message, cid)
            cid = reply.conversation_id
            print(key, result["status"], ascii(result.get("message", "")), result.get("errors") or "")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", type=int, default=range(1,36))
    asyncio.run(run(parser.parse_args().ids))
