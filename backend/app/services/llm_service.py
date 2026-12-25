from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
import json
from datetime import timedelta
import re

from pydantic import ValidationError
import groq
from langchain_groq import ChatGroq

from app.core import config
from app.services.request_contract import RequestParser, constrain
from app.services.rate_limit import Cooldown, quota
from app.services import turns, providers, interpretations, request_contract, thresholds
from app.agents import semantics, workflows, ranking
from app.services.diagnostics import InvalidChoice, Operation
from app.agents.objective import normalize_objective
from app.prompts.request_prompt import REQUEST_PROMPT, LOCAL_PROMPT
from app.agents.registry import registry
from app.schemas.business_request import BusinessRequest, END, START


class ProviderFailure(Exception):
    def __init__(self, status, detail, retry_after=None):
        self.retry_after = retry_after
        super().__init__(detail)
        self.status = status


def _compact_schema(node):
    """Remove display titles only, keeping property names and validation keywords."""
    if isinstance(node, dict):
        if isinstance(node.get("title"), str):
            del node["title"]
        for child in node.values():
            _compact_schema(child)
    elif isinstance(node, list):
        for child in node:
            _compact_schema(child)


def structured_model(schema, name):
    shape = turns.Turn.provider_schema() if schema is turns.Turn else schema.model_json_schema()
    if schema is BusinessRequest:
        constrain(shape)
    shape["required"] = list(shape["properties"])
    for field in shape["properties"].values():
        field.pop("default", None)
    for definition in shape.get("$defs", {}).values():
        if "properties" in definition:
            definition["required"] = list(definition["properties"])
            for field in definition["properties"].values():
                field.pop("default", None)
    if providers.active.get() == "ollama":
        return providers.local_model(shape)
    _compact_schema(shape)
    model = ChatGroq(model=config.GROQ_MODEL, api_key=config.GROQ_API_KEY,
                     temperature=0, timeout=25, max_retries=0)
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": name, "strict": True, "schema": shape},
    }
    return model.bind(response_format=response_format)


def _bindings():
    filters = {dept: sorted(names) for dept in registry.departments if (names := registry.filters([dept]))}
    return dict(
        departments=registry.describe(), start=START.isoformat(), end=END.isoformat(),
        rankers=registry.ranking_help(),
        extra_filters=str(filters) if filters else "none; omit filters",
        measures=", ".join(f"{k} ({m.unit})" for k, m in sorted(registry.measures().items())),
    )


def _template(provider):
    return LOCAL_PROMPT if provider == "ollama" else REQUEST_PROMPT


def _version():
    """Version the active interpretation contract, excluding credentials and conversation data."""
    provider = providers.active.get()
    shape = BusinessRequest.model_json_schema()
    constrain(shape)
    # Include the contracts behind the short department descriptions. Many tools
    # share a schema, so serialize each distinct input/output type only once.
    schemas = {}
    agents = []
    for agent in registry.discover(registry.departments):
        tools = []
        for cap in agent.capabilities:
            fields = cap.model_dump(mode="json", exclude={"input_schema","output_schema","handler","summarize"})
            for name in ("input_schema","output_schema"):
                schema = getattr(cap, name)
                if schema not in schemas:
                    schemas[schema] = schema.model_json_schema()
                fields[name] = schema.__module__ + "." + schema.__qualname__
            tools.append((fields, id(cap.handler), id(cap.summarize)))
        agents.append((agent.name, agent.department, id(agent.refine_selection), tools))
    # Callable identities are process-local, just like both caches. Reloading
    # Python starts with empty caches. Mutable policy tables are checked by value.
    rules = (
        request_contract.ALIASES, request_contract.SYMBOLS, thresholds.WORDS, thresholds.SCALE,
        semantics.SUPPLY_PATTERN, semantics.MEASURE_TERMS, semantics.STOCK_SUBSETS,
        ranking.WORDS, ranking.LOW, ranking.NUMBERS,
        [(r.name, r.intents, sorted(r.metrics), r.tools, r.edges, r.methods,
          r.monthly, r.ranking, id(r.eligible)) for r in workflows.REGISTRY],
        turns.RULES, id(turns.TurnParser.parse), id(turns.Turn.provider_schema.__func__), id(RequestParser.parse), id(normalize_objective), id(normalize_period),
    )
    state = (provider, providers.model_name(), repr(_template(provider).messages),
             _bindings(), shape, agents, list(schemas.values()), rules)
    return sha256(json.dumps(state, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_chain(version=None, *, incremental=False):
    return _chain(providers.active.get(), version or _version(), incremental)


@lru_cache(maxsize=4)
def _chain(provider, version, incremental):
    prompt = _template(provider).partial(**_bindings())
    if incremental:
        from app.prompts.request_prompt import template
        prompt = template(prompt.messages[0].prompt.template + turns.RULES).partial(**_bindings())
        return prompt | structured_model(turns.Turn, "conversation_update")
    return prompt | structured_model(BusinessRequest, "business_request")


def clear_caches():
    _chain.cache_clear()
    interpretations.clear()


build_chain.cache_clear = clear_caches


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
    if ("sales_growth" in request.condition_metrics and not request.start_date and not request.clarification_question
            and request.intent in ("analysis", "recommendation")):
        request.clarification_question = "Which time period should I use to measure sales growth?"
    return BusinessRequest.model_validate(request.model_dump())


def feedback(content, error):
    return [("assistant", content), ("human", f"Validation failed. Correct the previous JSON only. {error}")]


def completion_limit_reached(exc):
    """Groq sometimes supplies a status message in place of generated JSON."""
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body)
    if not isinstance(error, dict) or error.get("code") != "json_validate_failed":
        return False
    failed = error.get("failed_generation")
    return isinstance(failed, str) and bool(re.match(
        r"^\s*max(?:imum)?[ _]completion[ _]tokens\s+(?:reached|exceeded)\b", failed, re.I))


def rejected_output(exc):
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body)
    if not isinstance(error, dict) or error.get("code") not in {"json_validate_failed", "tool_use_failed"}:
        return None
    failed = error.get("failed_generation")
    if isinstance(failed, str) and failed.strip() and not completion_limit_reached(exc):
        return feedback(failed[:4000], str(error.get("message", "Follow the JSON schema."))[:500])
    return [("human", "The previous result failed schema validation. Return only valid JSON matching the schema.")]


@contextmanager
def model_attempt(operation, attempt, inputs, parser=None, max_attempts=2):
    """Retry only correctable responses. Record the error before handling it."""
    correction = None
    try:
        with operation.attempt(attempt) as record:
            try:
                yield record
            except groq.BadRequestError as exc:
                if completion_limit_reached(exc):
                    record["generation_failure"] = "completion_limit"
                if attempt < max_attempts:
                    correction = rejected_output(exc)
                    if (parser and correction and correction[0][0] == "human"
                            and providers.active.get() == "groq"
                            and config.GROQ_MODEL in {"openai/gpt-oss-20b","openai/gpt-oss-120b"}):
                        record["retry_strategy"] = "low_reasoning"
                    if parser and correction and correction[0][0] == "assistant":
                        try:
                            parser.parse(correction[0][1])
                        except (ValidationError, InvalidChoice):
                            if parser.hint:
                                correction[-1] = ("human", correction[-1][1] + " " + parser.hint)
                record["retry"] = bool(correction)
                raise
            except (ValidationError, InvalidChoice) as exc:
                if attempt < max_attempts and record["stage"] == "validation":
                    correction = feedback(record["response"].content, exc)
                    if parser and parser.hint:
                        correction[-1] = ("human", correction[-1][1] + " " + parser.hint)
                record["retry"] = bool(correction)
                raise
    except (groq.BadRequestError, ValidationError, InvalidChoice):
        if not correction:
            raise
        if record.get("retry_strategy") == "low_reasoning":
            # No candidate exists to correct. Keep the original prompt and strict schema.
            inputs["retry_low_reasoning"] = True
        else:
            inputs["correction"] = correction


async def validated_call(chain, inputs, parse, emit=None, *, operation="structured_call"):
    call = Operation(operation, inputs.get("department") if operation == "department_tools" else None)
    inputs = dict(inputs)
    for attempt in (1, 2):
        with model_attempt(call, attempt, inputs) as record:
            with providers.allowance(quota):
                record["provider_called"] = True
                result = await chain.ainvoke(inputs)
            record.update(response=result, stage="validation")
            return parse(result.content)
        if emit:
            emit("plan_retry")


def understand(message, history, *, max_attempts=2, reuse=False, previous=None):
    if max_attempts not in (1, 2):
        raise ValueError("Only one or two attempts allowed")
    if providers.active.get() == "groq" and not config.GROQ_API_KEY:
        raise ProviderFailure(503, "Configure GROQ_API_KEY in .env and restart Nexora.")
    try:
        call = Operation("business_request")
        version = _version()
        current = turns.selection(previous)
        selection = json.dumps(current, sort_keys=True, separators=(",", ":")) if current else ""
        identity = None
        if providers.active.get() == "groq":
            if reuse:
                identity = interpretations.key(providers.mode.get(), providers.model_name(), message, history, version + selection)
            cached = interpretations.lookup(identity) if identity is not None else None
            if cached is not None:
                with call.attempt(0) as record:
                    record.update(stage="cache", cache_hit=True)
                    return cached
            history = interpretations.recent(history)
        inputs = dict(message=message, history=history)
        if current:
            inputs["message"] = json.dumps({"selection": current, "message": message}, separators=(",", ":"))
            parser = turns.TurnParser(message, current)
        else:
            parser = RequestParser(message, history)
        for attempt in range(1, max_attempts + 1):
            with model_attempt(call, attempt, inputs, parser, max_attempts) as record:
                with providers.allowance(quota):
                    chain = build_chain(version, incremental=bool(current))
                    if inputs.pop("retry_low_reasoning", False):
                        record["reasoning_effort"] = "low"
                        chain = chain.first | chain.last.bind(reasoning_effort="low")
                    record["provider_called"] = True
                    result = chain.invoke(inputs)
                record.update(response=result, stage="validation")
                if parser.repair is not None:
                    record["correction_strategy"] = "merge_invalid_fields"
                request = parser.parse(result.content)
                if current and parser.clarifying:
                    # Ambiguous text can mention dates or thresholds without selecting them.
                    return request
                record["stage"] = "normalization"
                normalized = normalize_period(request, message)
                if identity is not None:
                    interpretations.save(identity, normalized)
                return normalized
    except providers.LocalError as exc:
        raise ProviderFailure(503, str(exc)) from None
    except groq.AuthenticationError:
        raise ProviderFailure(503, "Check the server's Groq credentials.") from None
    except Cooldown as exc:
        raise ProviderFailure(429, exc.reason, exc.seconds) from None
    except groq.APITimeoutError:
        raise ProviderFailure(504, "Groq timed out.") from None
    except groq.APIConnectionError:
        raise ProviderFailure(503, "Cannot reach Groq.") from None
    except groq.BadRequestError as exc:
        if rejected_output(exc):
            attempts = "two attempts" if max_attempts == 2 else "one attempt"
            raise ProviderFailure(502, f"Groq could not produce a valid structured response after {attempts}. Try rephrasing the request.") from None
        raise ProviderFailure(502, "Groq rejected the request (HTTP 400). Check the model and request format.") from None
    except groq.APIStatusError as exc:
        if exc.status_code >= 500:
            raise ProviderFailure(503, "Groq is temporarily unavailable. Retry shortly.") from None
        raise ProviderFailure(502, f"Groq rejected the request (HTTP {exc.status_code}).") from None
    except groq.GroqError:
        raise ProviderFailure(502, "Groq could not process the request. Please retry.") from None
    except (ValueError, TypeError):
        raise ProviderFailure(502, "Invalid structured model response.") from None
