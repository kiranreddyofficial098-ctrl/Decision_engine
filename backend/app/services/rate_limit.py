"""Single-model, process-local backoff shared by chat and workflow workers."""
from contextlib import contextmanager
from math import ceil, isfinite
import re
from threading import Lock
from time import monotonic

import groq


class Cooldown(groq.GroqError):
    def __init__(self, seconds, reason):
        self.seconds = seconds
        self.reason = reason
        super().__init__(f"{reason} Retry in {seconds} seconds.")


def details(exc):
    headers = exc.response.headers
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body)
    message = str(error.get("message", "")) if isinstance(error, dict) else ""
    # Only share allowlisted quota categories and numeric delays.
    kind = re.search(r"\b(tokens|requests) per (minute|day|hour|second)\b", message, re.I)
    reason = "Groq rate limit reached" + (f" ({kind[0].lower()})" if kind else "") + "."
    for key, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):
        try:
            seconds = float(headers.get(key, "")) / divisor
            if isfinite(seconds) and seconds > 0:
                return ceil(seconds), reason
        except ValueError:
            pass
    match = re.search(r"try again in\s+((?:\d+(?:\.\d+)?(?:ms|[dhms])\s*)+)", message, re.I)
    if match:
        units = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": .001}
        delay = sum(float(n)*units[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)(ms|[dhms])", match[1].lower()))
        if isfinite(delay) and delay > 0:
            return ceil(delay), reason
    return 30, reason + " No reset time supplied. Using a local pause."


class Quota:
    def __init__(self):
        self.lock = Lock()
        self.until = 0
        self.reason = ""

    def current(self):
        with self.lock:
            delay = ceil(self.until - monotonic())
            return Cooldown(delay, self.reason) if delay > 0 else None

    @contextmanager
    def call(self):
        blocked = self.current()
        if blocked:
            raise blocked
        try:
            yield
        except groq.RateLimitError as exc:
            delay, reason = details(exc)
            with self.lock:
                until = monotonic() + delay
                if until > self.until:
                    self.until, self.reason = until, reason
            raise self.current() or Cooldown(delay, reason) from None


quota = Quota()
