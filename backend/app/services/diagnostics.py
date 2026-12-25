"""Allowlisted diagnostics for model calls. Never serialize prompts, responses or exceptions."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import groq
from pydantic import ValidationError

from app.core import config
from app.services import providers
from app.services.rate_limit import Cooldown


trace_id = ContextVar("diagnostic_trace", default=None)
# Keep simulated unittest and pytest calls out of the local usage log.
_entry = getattr(sys.modules.get("__main__"), "__spec__", None)
_test_run = (getattr(_entry, "name", "") == "unittest.__main__" or "pytest" in sys.modules
             or "unittest" in getattr(sys, "orig_argv", ()))
LOG_PATH = Path(__file__).resolve().parents[2] / "logs" / ("test-operations.jsonl" if _test_run else "groq.jsonl")
logger = logging.getLogger("nexora.llm")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        logger.addHandler(RotatingFileHandler(LOG_PATH, maxBytes=5_000_000, backupCount=3,
                                              delay=True, encoding="utf-8"))
    except OSError:
        logger.addHandler(logging.StreamHandler())


@contextmanager
def trace(identifier=None):
    token = trace_id.set(identifier or uuid4().hex)
    try:
        yield trace_id.get()
    finally:
        trace_id.reset(token)


class InvalidChoice(ValueError):
    """Correctable model choice outside the allowed contract."""

    def __init__(self, message, *, repair_paths=(), missing_item=None):
        super().__init__(message)
        self.repair_paths = repair_paths
        self.missing_item = missing_item


# Model-level validators have no Pydantic field location. Only emit constant labels.
RULES = {
    "Conditions": ("conditions", "invalid_comparison"),
    "Unsupported requests cannot need clarification": ("clarification_question", "unexpected_question"),
    "Correction changed": ("correction", "constraint_count"),
    "Correction must": ("correction", "invalid_patch"),
    "Correction omitted": ("correction", "missing_patch"),
    "Unknown department": ("departments", "unknown_department"),
    "Missing department": ("departments", "missing_department"),
    "Both dates required": ("start_date,end_date", "missing_date"),
    "Invalid reporting range": ("start_date,end_date", "invalid_range"),
    "Invalid isoformat": ("start_date,end_date", "invalid_date"),
    "Unknown ranking": ("rankings", "unknown_entity_or_parent"),
    "Missing or circular ranking": ("rankings", "invalid_parent"),
    "Identical rankings": ("rankings", "duplicate_entity"),
    "Use each one-based ranking": ("operations", "invalid_rank_reference"),
    "Each operation must": ("operations", "invalid_source"),
    "Plan must apply": ("operations", "unused_operands"),
    "Duplicate grouping": ("totals_by", "duplicate_dimension"),
    "Specify only one ranking": ("rankings", "duplicate_entity"),
    "Expected ": ("rankings", "invalid_metric_or_limit"),
    "Grouped": ("rankings", "invalid_group_scope"),
    "Supported grouping": ("rankings.per", "unsupported_group"),
    "Use unique filters": ("filters", "unsupported_or_duplicate_filter"),
    "Select distinct tools": ("tools", "invalid_tool_selection"),
    "Missing required evidence": ("tools", "missing_evidence"),
    "Select tools supporting": ("tools", "missing_filter"),
    "Circular dependency": ("links", "cycle"),
    "Incompatible mapping": ("links", "incompatible_mapping"),
    "Missing or self dependency": ("links", "invalid_source"),
    "Unknown or duplicate target": ("links", "invalid_target"),
    "Missing required input": ("links", "missing_mapping"),
    "Missing mandatory mapping": ("links", "missing_mapping"),
    "Rank every supplied": ("ordered_ids", "invalid_priority_order"),
    "Choose at least": ("methods", "missing_method"),
    "Use one to five": ("insights", "invalid_finding_ids"),
    "Use short qualitative": ("insights", "invalid_explanation"),
}


def issue(message, field="$", code="invalid_choice"):
    for prefix, (location, reason) in RULES.items():
        if message.startswith(prefix):
            return {"field": location, "code": reason}
    return {"field": field, "code": code}


def validation_issues(exc):
    if isinstance(exc, InvalidChoice):
        return [issue(str(exc))]
    issues = []
    for item in exc.errors(include_input=False, include_context=False, include_url=False)[:12]:
        loc = item["loc"]
        # Unknown JSON properties can themselves contain private text.
        if item["type"] == "extra_forbidden":
            loc = loc[:-1]
        path = ".".join(map(str, loc)) or "$"
        issues.append(issue(item["msg"].removeprefix("Value error, "), path, item["type"]))
    return issues


def tokens(response, provider="groq"):
    def mapping(value):
        return value if isinstance(value, dict) else {}

    usage = mapping(getattr(response, "usage_metadata", None))
    metadata = mapping(getattr(response, "response_metadata", None))
    raw = mapping(metadata.get("token_usage"))

    def count(key, alias):
        for source in (usage, raw):
            for field in (key, alias):
                value = source.get(field)
                if type(value) is int and value >= 0:
                    return value
        return None
    prompt = count("input_tokens", "prompt_tokens")
    output = count("output_tokens", "completion_tokens")
    total = count("total_tokens", "total_tokens")
    if total is None and prompt is not None and output is not None:
        total = prompt + output
    result = {"input": prompt, "output": output, "total": total}
    if provider != "groq":
        return result
    cached = None
    for source in (usage, raw):
        for field in ("input_token_details", "prompt_tokens_details", "input_tokens_details"):
            details = mapping(source.get(field))
            value = details.get("cache_read", details.get("cached_tokens"))
            if type(value) is int and prompt is not None and 0 <= value <= prompt:
                cached = value
                break
        if cached is not None:
            break
    # Missing cache metadata is unknown. Total is then only a conservative upper bound.
    result.update(cached_input=cached, rate_limit_tokens=None)
    if cached is not None and total is not None and total >= prompt:
        result["rate_limit_tokens"] = total - cached
    return result


class Operation:
    def __init__(self, name, department=None):
        self.name = name
        self.department = department
        self.trace = trace_id.get() or uuid4().hex
        self.call_id = uuid4().hex

    @contextmanager
    def attempt(self, number):
        start = perf_counter()
        record = dict(timestamp=datetime.now(timezone.utc).isoformat(), trace_id=self.trace,
                      call_id=self.call_id, operation=self.name, department=self.department,
                      mode=providers.mode.get(), provider=providers.active.get(), model=providers.model_name(), attempt=number, outcome="success",
                      stage="provider", retry=False, provider_called=False)
        try:
            yield record
        except BaseException as exc:
            record.update(outcome="failure", error_type=type(exc).__name__)
            if isinstance(exc, Cooldown):
                record.update(source="groq" if record["provider_called"] else "local",
                              outcome="rate_limited" if record["provider_called"] else "blocked",
                              retry_after=exc.seconds, http_status=429)
            elif isinstance(exc, providers.LocalError):
                record["source"] = "ollama"
            elif isinstance(exc, groq.GroqError):
                body = getattr(exc, "body", None)
                body = body.get("error", body) if isinstance(body, dict) else {}
                code = body.get("code") if isinstance(body, dict) else None
                record.update(source="groq", http_status=getattr(exc, "status_code", None))
                if code in ("json_validate_failed", "tool_use_failed", "invalid_request_error",
                            "model_not_found", "context_length_exceeded"):
                    record["provider_code"] = code
            elif isinstance(exc, (ValidationError, InvalidChoice)):
                record.update(source="python", issues=validation_issues(exc))
            elif isinstance(exc, asyncio.CancelledError):
                record["outcome"] = "cancelled"
            else:
                record["source"] = "python"
            raise
        finally:
            response = record.pop("response", None)
            record["duration_ms"] = round((perf_counter()-start)*1000, 2)
            try:
                record["tokens"] = tokens(response, record["provider"])
                if record["provider"] == "groq" and not record["provider_called"]:
                    record["tokens"]["rate_limit_tokens"] = 0
                logger.info(json.dumps(record, separators=(",", ":")))
            except Exception:
                # A broken sink must never trigger a retry or mask the original failure.
                logging.getLogger(__name__).warning("Unable to write model diagnostics")
