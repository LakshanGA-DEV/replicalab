"""Agent runtime: typed contracts, tool permissions, retries and an execution log.

Agents are fixed steps called by application services. They cannot call each other, so
delegation cannot loop. An agent sees only the tools it declares. No tool approves an
experiment, changes a protocol or sets a verification outcome.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session

from replicalab.core.enums import AgentState
from replicalab.core.errors import AppError, Forbidden, Unavailable
from replicalab.core.observability import metrics, trace_id
from replicalab.db.models import AgentExecution

log = logging.getLogger("replicalab.agents")


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass
class Tools:
    """The tools handed to one agent. Asking for anything else is refused and logged."""

    allowed: frozenset[str]
    available: dict[str, Callable[..., Any]] = field(default_factory=dict)
    used: list[str] = field(default_factory=list)

    def __call__(self, name: str, *args: Any, **kwargs: Any) -> Any:
        if name not in self.allowed or name not in self.available:
            raise Forbidden(f"This agent may not use {name}.", code="agent_permission")
        self.used.append(name)
        return self.available[name](*args, **kwargs)


@dataclass(frozen=True)
class Agent[In: Contract, Out: Contract]:
    key: str
    name: str
    responsibility: str
    version: str
    input: type[In]
    output: type[Out]
    tools: frozenset[str]
    work: Callable[[In, Tools], Out]
    failure_conditions: tuple[str, ...]
    max_attempts: int = 1
    budget_seconds: float = 300.0

    def card(self) -> dict[str, Any]:
        return {
            "key": self.key, "name": self.name, "responsibility": self.responsibility,
            "version": self.version, "tools": sorted(self.tools),
            "failure_conditions": list(self.failure_conditions),
            "max_attempts": self.max_attempts, "budget_seconds": self.budget_seconds,
            "input_schema": self.input.model_json_schema(),
            "output_schema": self.output.model_json_schema(),
        }  # fmt: skip


class AgentFailed(AppError):
    status, code = 500, "agent_failed"


def execute[In: Contract, Out: Contract](
    db: Session, agent: Agent[In, Out], data: In, *, project_id: str, subject_id: str = "",
    tools: dict[str, Callable[..., Any]] | None = None, mode: str = "deterministic",
    sleep: Callable[[float], None] = time.sleep,
) -> Out:  # fmt: skip
    """Run an agent and keep a record of the attempt, whatever happens."""
    row = AgentExecution(
        project_id=project_id, agent=agent.key, agent_version=agent.version, mode=mode,
        subject_id=subject_id, trace_id=trace_id.get(), state=AgentState.RUNNING,
        input=_brief(data.model_dump(mode="json")),
    )  # fmt: skip
    db.add(row)
    db.commit()
    kit = Tools(agent.tools, tools or {})
    started = time.monotonic()
    error: AppError | None = None
    for attempt in range(1, agent.max_attempts + 1):
        row.attempts = attempt
        try:
            result = agent.work(data, kit)
            result = agent.output.model_validate(result.model_dump())
        except Unavailable as exc:  # Only outages are worth repeating.
            error = exc
            if attempt < agent.max_attempts and time.monotonic() - started < agent.budget_seconds:
                sleep(0.5 * 2**attempt)
                continue
        except AppError as exc:
            error = exc
        except ValidationError as exc:
            error = AgentFailed(
                f"{agent.name} broke its output contract: {exc.error_count()} errors."
            )
        except Exception as exc:
            _record_failure(db, row, f"{type(exc).__name__}: {exc}", started)
            raise
        else:
            row.state = AgentState.SUCCEEDED
            row.output = _brief(result.model_dump(mode="json"), 500) | {"tools_used": kit.used}
            row.duration_ms = int((time.monotonic() - started) * 1000)
            db.commit()
            metrics.count("replicalab_agent_runs_total", agent=agent.key, ok="1")
            return result
        break
    assert error is not None
    _record_failure(db, row, error.message, started)
    metrics.count("replicalab_agent_runs_total", agent=agent.key, ok="0")
    log.warning("agent failed", extra={"fields": {"agent": agent.key, "error": error.message}})
    raise error


def _record_failure(db: Session, row: AgentExecution, message: str, started: float) -> None:
    db.rollback()
    row = db.get(AgentExecution, row.id) or row
    row.state, row.error = AgentState.FAILED, message[:2000]
    row.duration_ms = int((time.monotonic() - started) * 1000)
    db.commit()


def _brief(value: Any, limit: int = 30) -> Any:
    """Keep the log readable: long lists and texts are cut, and the cut is visible."""
    if isinstance(value, dict):
        return {k: _brief(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        head = [_brief(v, limit) for v in value[:limit]]
        return [*head, f"… {len(value) - limit} more"] if len(value) > limit else head
    if isinstance(value, str) and len(value) > 1200:
        return value[:1200] + "…"
    return value
