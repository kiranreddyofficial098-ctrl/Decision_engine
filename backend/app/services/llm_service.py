from functools import lru_cache
from datetime import timedelta
import re

from pydantic import ValidationError
import groq
from langchain_groq import ChatGroq

from app.core import config
from app.agents.objective import normalize_objective
from app.agents.workflows import descriptions
from app.prompts.request_prompt import REQUEST_PROMPT
from app.agents.registry import registry
from app.schemas.business_request import BusinessRequest, END, START


class ProviderFailure(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


def structured_model(schema, name):
    model = ChatGroq(model=config.GROQ_MODEL, api_key=config.GROQ_API_KEY,
                     temperature=0, timeout=25, max_retries=0)
    shape = schema.model_json_schema()
    shape["required"] = list(shape["properties"])
    for field in shape["properties"].values():
        field.pop("default", None)
    for definition in shape.get("$defs", {}).values():
        if "properties" in definition:
            definition["required"] = list(definition["properties"])
            for field in definition["properties"].values():
                field.pop("default", None)
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": name, "strict": True, "schema": shape},
    }
    return model.bind(response_format=response_format)


@lru_cache(maxsize=1)
def build_chain():
    return REQUEST_PROMPT.partial(workflows=descriptions(), rankers=registry.ranking_help()) | structured_model(BusinessRequest, "business_request")


def normalize_period(request, message):
    """Anchor explicit day counts to the final day of the synthetic snapshot."""
    if request.intent in {"unsupported", "unrelated"}:
        return request
    normalize_objective(request, message)
    days = re.search(r"\b(?:last|past|previous)\s+(\d{1,6})\s+days?\b", message, re.I)
    if days:
        count = int(days[1])
        if not 1 <= count <= (END - START).days + 1:
            request.start_date = request.end_date = None
            request.clarification_question = "Choose a period of 1 to 365 days within the snapshot."
        else:
            request.start_date = (END - timedelta(days=count - 1)).isoformat()
            request.end_date = END.isoformat()
    if re.search(r"\b(monthly|month.by.month|trend\w*|growth|rising|declin\w*|increasing)\b",
                 request.objective + " " + message, re.I):
        request.monthly = True
    return BusinessRequest.model_validate(request.model_dump())


def feedback(content, error):
    return [("assistant", content), ("human", f"Validation failed. Correct the previous JSON only. {error}")]


def rejected_output(exc):
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body)
    if not isinstance(error, dict) or error.get("code") not in {"json_validate_failed", "tool_use_failed"}:
        return None
    failed = error.get("failed_generation")
    if isinstance(failed, str) and failed:
        return feedback(failed[:4000], str(error.get("message", "Follow the JSON schema."))[:500])
    return [("human", "The previous result failed schema validation. Return only valid JSON matching the schema.")]


async def validated_call(chain, inputs, parse, emit=None):
    for attempt in range(2):
        try:
            result = await chain.ainvoke(inputs)
        except groq.BadRequestError as exc:
            correction = rejected_output(exc)
            if attempt or not correction:
                raise
            if emit:
                emit("plan_retry")
            inputs = dict(inputs, correction=correction)
            continue
        try:
            return parse(result.content)
        except (ValidationError, InvalidChoice) as exc:
            if attempt:
                raise
            if emit:
                emit("plan_retry")
            inputs = dict(inputs, correction=feedback(result.content, exc))


class InvalidChoice(ValueError):
    """Correctable model choice outside the allowed contract."""


def understand(message, history):
    if not config.GROQ_API_KEY:
        raise ProviderFailure(503, "Configure GROQ_API_KEY in .env and restart Nexora.")
    try:
        inputs = dict(message=message, history=history, departments=registry.describe(), start=START, end=END)
        chain = build_chain()
        for attempt in range(2):
            try:
                result = chain.invoke(inputs)
            except groq.BadRequestError as exc:
                correction = rejected_output(exc)
                if attempt or not correction:
                    raise
                inputs["correction"] = correction
                continue
            try:
                request = BusinessRequest.model_validate_json(result.content)
                break
            except ValidationError as exc:
                if attempt:
                    raise
                inputs["correction"] = feedback(result.content, exc)
        return normalize_period(request, message)
    except groq.AuthenticationError:
        raise ProviderFailure(503, "Check the server's Groq credentials.") from None
    except groq.RateLimitError:
        raise ProviderFailure(429, "Groq rate limit reached. Retry later.") from None
    except groq.APITimeoutError:
        raise ProviderFailure(504, "Groq timed out.") from None
    except groq.APIConnectionError:
        raise ProviderFailure(503, "Cannot reach Groq.") from None
    except groq.GroqError:
        raise ProviderFailure(502, "Groq request failed. Check model configuration.") from None
    except (ValueError, TypeError):
        raise ProviderFailure(502, "Invalid structured model response.") from None
