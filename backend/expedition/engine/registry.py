"""Action registry. Each action type has a check (may it happen?) and an effect (what it does).

The check runs immediately before the effect, against the current state, so two
agents can never both spend the same resource.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..domain.actions import Action
from ..domain.enums import EventType
from ..domain.models import Agent
from .context import TurnContext

Check = Callable[[TurnContext, Agent, Any], str | None]
Effect = Callable[[TurnContext, Agent, Any], str]

_CHECKS: dict[str, Check] = {}
_EFFECTS: dict[str, Effect] = {}


def check(kind: str) -> Callable[[Check], Check]:
    def register(fn: Check) -> Check:
        _CHECKS[kind] = fn
        return fn

    return register


def effect(kind: str) -> Callable[[Effect], Effect]:
    def register(fn: Effect) -> Effect:
        _EFFECTS[kind] = fn
        return fn

    return register


def registered() -> tuple[set[str], set[str]]:
    return set(_CHECKS), set(_EFFECTS)


def execute(ctx: TurnContext, agent: Agent, action: Action) -> tuple[bool, str]:
    """Validate and apply one action. Refusals are reported to the agent, never raised."""
    if not agent.alive:
        return False, "no longer active"
    problem = _CHECKS[action.type](ctx, agent, action)
    if problem:
        agent.metrics.invalid_actions += 1
        if action.type != "spawn":  # a refused creation has its own event
            ctx.emit(EventType.ACTION_REJECTED, f"{agent.name} could not {action.type.replace('_', ' ')}: {problem}",
                     agent.id, team=agent.team_id, action=action.type, reason=problem)
        return False, problem
    return True, _EFFECTS[action.type](ctx, agent, action)
