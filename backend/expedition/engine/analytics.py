"""Measurements taken once per turn. Read-only with respect to the game."""

from __future__ import annotations

from collections import Counter
from math import log2

from ..domain.enums import OPEN_TASK_STATES, TaskStatus
from ..domain.models import GameState, Stock, TurnStats
from .context import TurnContext, put
from .perception import coalition_stock, readiness


def nesting(state: GameState, team_id: str) -> int:
    depth, team = 0, state.teams.get(team_id)
    while team and team.parent_team and depth < 50:
        depth += 1
        team = state.teams.get(team.parent_team)
    return depth


def complexity(state: GameState) -> float:
    """Entropy of how agents are spread over teams, scaled by how deeply teams nest.

    Zero for a crowd without teams or a single flat team; it grows as agents split
    into more teams of similar size and as those teams stack into hierarchies.
    """
    sizes = Counter(a.team_id for a in state.living() if a.team_id)
    total = sum(sizes.values())
    if not total:
        return 0.0
    entropy = -sum(n / total * log2(n / total) for n in sizes.values())
    depth = sum(nesting(state, team_id) * n for team_id, n in sizes.items()) / total
    return round(entropy * (1 + depth) + 0.5 * len(state.alliances), 3)


def stage_progress(state: GameState) -> float:
    stage = state.current_stage()
    best = 0.0
    for org in state.organizations():
        stock, level = coalition_stock(state, org.id)
        best = max(best, readiness(stage, stock, level))
    return round(min(1.0, (min(state.stage, len(state.rules.stages)) + best) / len(state.rules.stages)), 3)


def measure(ctx: TurnContext) -> TurnStats:
    state = ctx.state
    alive = state.living()
    stock: Stock = {}
    for settlement in state.settlements.values():
        put(stock, settlement.stock)
    teamed = [ctx.scores[a.id] for a in alive if a.team_id and len(state.teams[a.team_id].members) > 1]
    solo = [ctx.scores[a.id] for a in alive if not (a.team_id and len(state.teams[a.team_id].members) > 1)]
    objectives = [o for a in state.agents.values() for o in a.objectives if o.status != "dropped"]
    closed = [t for t in state.tasks.values() if t.status not in OPEN_TASK_STATES]
    return TurnStats(
        turn=state.turn,
        alive=len(alive),
        created=ctx.created,
        ended=ctx.ended,
        teams=sum(1 for t in state.teams.values() if t.active),
        organizations=len(state.organizations()),
        alliances=len(state.alliances),
        max_depth=max((a.generation for a in alive), default=0),
        complexity=complexity(state),
        stock=stock,
        gathered=round(ctx.gathered, 2),
        consumed=round(ctx.consumed, 2),
        tasks_open=len(state.tasks) - len(closed),
        tasks_completed=sum(1 for t in closed if t.status == TaskStatus.COMPLETED)
        + state.counters.get("tasks_archived_ok", 0),
        tasks_closed=len(closed) + state.counters.get("tasks_archived", 0),
        objectives_completed=sum(1 for o in objectives if o.status == "done"),
        objectives_total=len(objectives),
        messages=ctx.messages,
        team_rate=round(sum(teamed) / len(teamed), 3) if teamed else None,
        solo_rate=round(sum(solo) / len(solo), 3) if solo else None,
        objective_progress=stage_progress(state),
        llm_calls=state.llm_calls,
        llm_tokens=state.llm_tokens,
    )
