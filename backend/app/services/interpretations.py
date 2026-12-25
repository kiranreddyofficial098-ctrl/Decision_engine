"""Process-local copies of validated read interpretations. Never retain query results."""
from collections import OrderedDict
from hashlib import sha256
import json
from threading import Lock
from time import monotonic

from app.schemas.business_request import BusinessRequest

_entries = OrderedDict()
_lock = Lock()


def recent(history):
    """Keep all user constraints, questions and approvals. Trim older acknowledgments."""
    return [(role, text) for i, (role, text) in enumerate(history)
            if i >= len(history) - 4 or role != "ai" or not text.startswith("Understood: ")
            or "require human approval" in text]


def key(mode, model, message, history, version):
    payload = [version, mode, model, message, history]
    return sha256(json.dumps(payload, ensure_ascii=False).encode()).digest()


def lookup(identity):
    with _lock:
        entry = _entries.get(identity)
        if not entry:
            return None
        expires, payload = entry
        if expires <= monotonic():
            del _entries[identity]
            return None
        _entries.move_to_end(identity)
    return BusinessRequest.model_validate_json(payload)


def save(identity, request):
    if (request.intent not in ("report", "analysis", "recommendation")
            or request.clarification_question or request.write_action or request.order_quantity is not None):
        return
    payload = request.model_dump_json()
    with _lock:
        _entries[identity] = monotonic() + 300, payload
        _entries.move_to_end(identity)
        if len(_entries) > 128:
            _entries.popitem(last=False)


def clear():
    with _lock:
        _entries.clear()
