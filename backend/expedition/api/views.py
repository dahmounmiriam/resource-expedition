"""What viewers see. A frame is a compact picture of one turn, enough to draw or replay it."""

from __future__ import annotations

from typing import Any

from ..domain.enums import OPEN_TASK_STATES
from ..domain.models import Agent, GameState
from ..engine.analytics import stage_progress
from ..engine.perception import coalition_stock, readiness


def _r(value: float) -> float:
    return round(value, 1)


def _stock(stock: dict) -> dict[str, float]:
    return {str(k): _r(v) for k, v in stock.items()}


def frame(state: GameState) -> dict[str, Any]:
    stage = state.current_stage()
    orgs = []
    for org in state.organizations():
        stock, level = coalition_stock(state, org.id)
        orgs.append({"id": org.id, "size": len(state.org_members(org.id)), "ready": readiness(stage, stock, level),
                     "allies": sorted(state.allies(org.id))})
    fog = 0
    for agent in state.agents.values():
        fog |= int(agent.memory.known_map, 16)
    return {
        "turn": state.turn,
        "status": state.status.value,
        "outcome": state.outcome.value if state.outcome else None,
        "winners": state.winners,
        "stage": {
            "index": state.stage, "count": len(state.rules.stages), "name": stage.name,
            "description": stage.description, "level": stage.level, "stock": _stock(stage.stock),
        },
        "progress": stage_progress(state),
        "agents": [_agent(state, a) for a in state.agents.values()],
        "teams": [
            {
                "id": t.id, "name": t.name, "leader": t.leader, "members": len(t.members), "parent": t.parent_team,
                "org": state.org_of_team(t.id) if t.active else None, "active": t.active, "score": _r(t.score),
                "rate": round(sum(t.recent_scores) / len(t.recent_scores), 2) if t.recent_scores else 0,
                "created": t.created_turn, "done": t.tasks_completed, "failed": t.tasks_failed,
                "objective": {"title": t.objective.title, "progress": _r(t.objective.progress),
                              "goal": _r(t.objective.goal.amount), "status": t.objective.status}
                if t.objective else None,
            }
            for t in state.teams.values()
        ],
        "orgs": orgs,
        "alliances": [list(a.teams) for a in state.alliances.values()],
        "settlements": [
            {"id": s.id, "name": s.name, "x": s.pos[0], "y": s.pos[1], "team": s.team_id, "level": s.level,
             "work": _r(s.work), "stock": _stock(s.stock)}
            for s in state.settlements.values()
        ],
        "nodes": [
            {"id": n.id, "kind": n.kind.value, "x": n.pos[0], "y": n.pos[1], "amount": round(n.amount),
             "capacity": round(n.capacity)}
            for n in state.nodes.values() if n.found_by
        ],
        "sites": [
            {"id": s.id, "name": s.name, "x": s.pos[0], "y": s.pos[1], "progress": round(s.progress / s.effort, 2),
             "done": s.done_turn is not None}
            for s in state.sites.values() if s.found_by
        ],
        "threats": [{"id": t.id, "name": t.name, "x": t.pos[0], "y": t.pos[1], "hp": _r(t.hp)}
                    for t in state.threats.values()],
        "effects": [{"kind": e.kind, "name": e.name, "until": e.until} for e in state.effects],
        "fog": format(fog, "x"),
        "stats": state.history[-1].model_dump(mode="json") if state.history else None,
    }


def _agent(state: GameState, a: Agent) -> dict[str, Any]:
    window = a.metrics.recent_scores
    return {
        "id": a.id, "name": a.name, "role": a.role, "gen": a.generation, "parent": a.parent_id, "team": a.team_id,
        "org": state.org_of(a) if a.alive else None, "state": a.state.value, "alive": a.alive,
        "energy": round(a.energy), "x": a.pos[0], "y": a.pos[1], "score": _r(a.metrics.score),
        "rate": round(sum(window) / len(window), 2) if window else 0, "action": a.last_action, "thought": a.thought,
        "born": a.created_turn, "ended": a.ended_turn, "created": a.metrics.agents_created,
    }


def agent_detail(state: GameState, agent: Agent) -> dict[str, Any]:
    """Everything a person may inspect about one agent."""

    def named(agent_id: str | None) -> dict | None:
        other = state.agents.get(agent_id or "")
        return {"id": other.id, "name": other.name, "role": other.role, "alive": other.alive} if other else None

    team = state.teams.get(agent.team_id or "")
    tasks = [t for t in state.tasks.values() if agent.id in (t.assignee, t.issuer)]
    tasks.sort(key=lambda t: (t.status not in OPEN_TASK_STATES, -t.created_turn))
    data = agent.model_dump(mode="json", exclude={"memory", "inbox", "parent_id", "children", "team_id"})
    data |= {
        "alive": agent.alive,
        "parent": named(agent.parent_id),
        "children": [named(c) for c in agent.children],
        "team": {"id": team.id, "name": team.name, "leads": team.leader == agent.id} if team else None,
        "surveyed": round(int(agent.memory.known_map, 16).bit_count()
                          / (state.rules.world.width * state.rules.world.height), 3),
        "memory": {
            "episodes": [e.model_dump() for e in agent.memory.episodes[::-1][:20]],
            "places_known": len(agent.memory.nodes),
            "told_by_others": sum(1 for n in agent.memory.nodes.values() if n.source),
            "lessons": agent.memory.lessons.model_dump(),
        },
        "trust": sorted(
            ({**(named(k) or {}), "value": v} for k, v in agent.memory.trust.items() if abs(v) >= 0.05),
            key=lambda t: -abs(t["value"]),
        )[:10],
        "tasks": [
            {"id": t.id, "title": t.title, "status": t.status.value, "progress": _r(t.progress),
             "goal": _r(t.goal.amount), "deadline": t.deadline, "issuer": named(t.issuer),
             "assignee": named(t.assignee), "mine": t.assignee == agent.id, "trail": t.trail}
            for t in tasks[:14]
        ],
    }
    return data


def personas(state: GameState) -> dict[str, Any]:
    """What every agent was made with. It never changes, so viewers ask once instead of getting it each turn."""
    return {a.id: a.model_dump(mode="json", include={"skills", "tools", "personality"}) for a in state.agents.values()}


def meta(state: GameState) -> dict[str, Any]:
    """The parts of a game that rarely change."""
    return {
        "id": state.id, "name": state.name, "seed": state.seed, "terrain": state.terrain,
        "max_turns": state.rules.max_turns, "rules": state.rules.model_dump(mode="json"),
    }
