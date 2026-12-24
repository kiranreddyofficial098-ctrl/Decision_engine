"""Single-process workflow records. HTTP and WebSocket clients share snapshots."""
import asyncio
import groq
from app.services.providers import using, LocalError
from app.services.diagnostics import trace, trace_id
from app.services.rate_limit import Cooldown, quota
from datetime import datetime, timezone
from threading import Lock
from time import monotonic

from app.orchestration.orchestrator import orchestrate
from app.agents import execution
from app.schemas.research import FilterError
from app.services.llm_service import InvalidChoice
from app.orchestration.state import WorkflowState

TERMINAL = {"completed", "failed", "cancelled", "waiting_for_approval"}


class Job:
    def __init__(self, state):
        self.trace_id = trace_id.get()
        self.state = state
        self.events = []
        self.changed = asyncio.Event()
        self.runner = None
        self.checkpoints = {}
        self.review_lock = asyncio.Lock()
        self.updated = monotonic()

    def emit(self, event, task_id=None, plan=None, result=None):
        if result is not None:
            self.state.task_results[task_id] = result
        if plan:
            self.state.plan = plan
            self.state.status = "running"
        self.updated = monotonic()
        self.events.append(dict(event=event, task_id=task_id,
                                timestamp=datetime.now(timezone.utc).isoformat()))
        self.changed.set()
        self.changed = asyncio.Event()

    def snapshot(self):
        data = self.state.model_dump(mode="json", exclude={"business_request", "latest_message"})
        blocked = quota.current() if self.state.provider != "ollama" else None
        if blocked:
            data["cooldown"] = {"seconds": blocked.seconds, "reason": blocked.reason}
        return dict(**data, mode="simulation", events=self.events.copy())

    def start(self):
        if self.state.status == "pending":
            self.state.status = "planning"
            self.emit("workflow_started")
            # The workflow starts in a different HTTP request. Tasks inherit this context.
            with trace(self.trace_id):
                self.runner = asyncio.create_task(self.run())

    async def run(self):
        try:
            with using(self.state.provider):
                async with asyncio.timeout(75 if self.state.provider == "groq" else 600):
                    output = await orchestrate(self.state, self.emit)
            # Graph output may serialize nested models. Early exits return partial state.
            self.state = WorkflowState.model_validate(self.state.model_dump() | output)
            req = self.state.business_request
            if (req.intent == "write" or
                    (req.intent == "recommendation" and self.state.status == "completed")):
                self.state.status = "running"
                self.emit("checking_proposals")
                proposals, warnings = await asyncio.to_thread(execution.propose_orders, self.state, output)
                self.state.errors.extend(warnings)
                for proposal in proposals:
                    key = str(proposal.id)
                    self.checkpoints[key] = await asyncio.to_thread(execution.suspended, proposal)
                    record = await asyncio.to_thread(execution.save_pending, proposal)
                    self.state.reviews.append(execution.public(record))
                if proposals:
                    self.state.requires_approval = True
                    self.state.status = "waiting_for_approval"
                    if req.intent == "write":
                        self.state.final_response = "I prepared a simulated purchase order. No order has been placed."
                    self.state.final_response += " Admin review is required."
                elif req.intent == "write":
                    self.state.status = "failed"
                    self.state.requires_approval = False
                else:
                    self.state.status = "completed"
        except FilterError as exc:
            self.state.status = "failed"
            self.state.errors.append(str(exc))
        except asyncio.CancelledError:
            return
        except InvalidChoice:
            self.state.errors.append("Could not connect the selected tools safely. Specify which products to select first.")
            self.state.status = "failed"
        except LocalError as exc:
            self.state.errors.append(str(exc))
            self.state.status = "failed"
        except groq.BadRequestError:
            self.state.errors.append("Groq rejected a planning request. Check the selected model and structured output settings.")
            self.state.status = "failed"
        except (Cooldown, groq.RateLimitError) as exc:
            self.state.errors.append(str(exc) if isinstance(exc, Cooldown) else "Groq rate limit reached during planning.")
            self.state.status = "failed"
        except Exception as exc:
            self.state.errors.append(f"Workflow stopped ({type(exc).__name__}).")
            self.state.status = "failed"
        self.emit("workflow_" + self.state.status)

    def cancel(self):
        if self.events and self.events[-1]["event"] == "checking_proposals":
            return
        if self.state.status not in TERMINAL:
            if self.runner:
                self.runner.cancel()
            self.state.status = "cancelled"
            self.emit("workflow_cancelled")


_jobs = {}
_lock = Lock()


def remember(state):
    with _lock:
        if len(_jobs) >= 256:
            inactive = [k for k, job in _jobs.items() if job.state.status not in {"planning", "running"}]
            if not inactive:
                raise RuntimeError("Workflow capacity reached")
            del _jobs[min(inactive, key=lambda key: _jobs[key].updated)]
        _jobs[state.workflow_id] = Job(state)


def lookup(key):
    with _lock:
        return _jobs.get(key)
