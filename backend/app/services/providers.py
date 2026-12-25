"""Per-request model selection. Local prompts stay on the loopback interface."""
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from typing import Literal

import httpx
import re
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.core import config

Provider = Literal["groq", "ollama", "hybrid"]
mode = ContextVar("llm_mode", default="groq")
active = ContextVar("llm_provider", default="groq")
LOCAL_API = "http://127.0.0.1:11434/api/chat"


class LocalError(RuntimeError):
    """Safe error for local inference, with no prompt or response content."""


@contextmanager
def using(provider: Provider):
    if provider not in ("groq", "ollama", "hybrid"):
        raise ValueError("Unknown model provider")
    selected = mode.set(provider)
    token = active.set("groq" if provider == "hybrid" else provider)
    try:
        yield
    finally:
        active.reset(token)
        mode.reset(selected)


@contextmanager
def insight_route():
    """Scope the physical provider to this task, including validation retries."""
    token = active.set("ollama" if mode.get() == "hybrid" else active.get())
    try:
        yield
    finally:
        active.reset(token)


def allowance(quota):
    return quota.call() if active.get() == "groq" else nullcontext()


def model_name():
    return config.OLLAMA_MODEL if active.get() == "ollama" else config.GROQ_MODEL


def needs_reasoning(message):
    """Reserve local thinking for linked selections and compound comparisons."""
    comparisons = re.findall(r"\b(?:below|above|under|over|at least|at most|less than|more than)\b|[<>]", message, re.I)
    ranks = re.findall(r"\b(?:top|bottom|highest|lowest|best|worst)\b", message, re.I)
    return (len(comparisons) + len(ranks) >= 2 or
            bool(ranks and re.search(r"\b(each|per|within|reorder|sufficient)\b", message, re.I)))


def local_model(shape):
    roles = {"system": "system", "human": "user", "ai": "assistant"}

    def invoke(prompt):
        messages = [{"role": roles[msg.type], "content": msg.content} for msg in prompt.to_messages()]
        think = (config.OLLAMA_SELECTIVE_THINKING and shape.get("title") in ("BusinessRequest", "Turn")
                 and not messages[-1]["content"].startswith("Validation failed.")
                 and needs_reasoning(messages[-1]["content"]))
        payload = dict(model=config.OLLAMA_MODEL, messages=messages, format=shape, stream=False,
                       think=think, options={"temperature": 0, "num_ctx": 4096, "num_predict": 1600})
        try:
            response = httpx.post(LOCAL_API, json=payload, timeout=180, trust_env=False)
            if response.status_code == 404:
                raise LocalError(f"Install the local model with ollama pull {config.OLLAMA_MODEL}.")
            response.raise_for_status()
            data = response.json()
            content = data["message"]["content"]
            if not isinstance(content, str):
                raise ValueError()
            inputs, outputs = data.get("prompt_eval_count"), data.get("eval_count")
            usage = None
            if isinstance(inputs, int) and isinstance(outputs, int):
                usage = dict(input_tokens=inputs, output_tokens=outputs, total_tokens=inputs+outputs)
            return AIMessage(content=content, usage_metadata=usage)
        except httpx.TimeoutException:
            raise LocalError("Ollama timed out. Check local memory usage and try again.") from None
        except httpx.ConnectError:
            raise LocalError("Cannot reach Ollama. Open Ollama or run ollama serve.") from None
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise LocalError("Local inference failed. Check Ollama and available memory.") from None

    return RunnableLambda(invoke, name="Ollama")
