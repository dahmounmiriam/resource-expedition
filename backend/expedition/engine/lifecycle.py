"""Centralized agent lifecycle.

Deciding to create an agent belongs to agents. Whether that is possible, what it
costs and how it happens belongs here. This is the only module that adds agents
to a game or moves one into a terminal state.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from ..domain.actions import AgentBlueprint, Spawn
from ..domain.enums import (
    OPEN_TASK_STATES,
    TERMINAL_STATES,
    AgentState,
    EventType,
    Resource,
    TaskStatus,
)
from ..domain.models import Agent, GameState, Objective, Personality, Pos, Stock, Task, distance
from ..domain.observation import SpawnLimits
from ..domain.rules import FounderSpec
from . import teams
from .context import TurnContext, can_afford, fmt, put, take
from .geography import nearest_settlement
from .work import close_task

S = AgentState
TRANSITIONS: dict[AgentState, frozenset[AgentState]] = {
    S.CREATED: frozenset({S.ACTIVE}) | TERMINAL_STATES,
    S.ACTIVE: frozenset({S.PLANNING}) | TERMINAL_STATES,
    S.PLANNING: frozenset({S.EXECUTING}) | TERMINAL_STATES,
    S.EXECUTING: frozenset({S.EVALUATING}) | TERMINAL_STATES,
    S.EVALUATING: frozenset({S.ACTIVE}) | TERMINAL_STATES,
}

_ONSETS = ["Al", "Bre", "Cal", "Dor", "El", "Fen", "Gal", "Hal", "Il", "Jor", "Ka", "Lor", "Mi", "Nev", "Or",
           "Per", "Quin", "Ro", "Sel", "Tam", "Ul", "Ves", "Wy", "Yar", "Zan"]
_CODAS = ["a", "an", "ek", "en", "ia", "in", "is", "ith", "o", "on", "or", "ra", "rin", "sa", "ta", "va", "wen", "yx"]


class IllegalTransition(RuntimeError):
    pass


@dataclass
class SpawnResult:
    ok: bool
    reason: str = ""
    created: list[Agent] = field(default_factory=list)
    cost: Stock = field(default_factory=dict)


def transition(agent: Agent, to: AgentState, turn: int) -> None:
    if to not in TRANSITIONS.get(agent.state, frozenset()):
        raise IllegalTransition(f"{agent.id}: {agent.state} -> {to}")
    agent.state = to
    agent.state_log.append((turn, to))
    del agent.state_log[:-15]


def new_name(state: GameState, rng: random.Random) -> str:
    taken = {a.name for a in state.agents.values()}
    for _ in range(200):
        name = rng.choice(_ONSETS) + rng.choice(_CODAS)
        if name not in taken:
            return name
    return f"{rng.choice(_ONSETS)}{rng.choice(_CODAS)} {len(taken)}"


# --- arrivals from outside ----------------------------------------------------


def land_founder(ctx: TurnContext, spec: FounderSpec, pos: Pos, rng: random.Random, origin: str) -> Agent:
    """Agents that arrive with the expedition itself; they have no creator."""
    state = ctx.state
    traits = {
        name: round(min(1, max(0, spec.leaning.get(name, 0.5) + rng.uniform(-0.25, 0.25))), 2)
        for name in Personality.model_fields
    }
    taken = {a.name for a in state.agents.values()}
    agent = Agent(
        id=state.next_id("a"),
        name=spec.name if spec.name not in taken else new_name(state, rng),
        role=spec.role,
        personality=Personality(**traits),
        skills=dict(spec.skills),
        tools=list(spec.tools),
        pos=pos,
        energy=state.rules.economy.max_energy,
        inventory={Resource.FOOD: 14.0, Resource.WOOD: 10.0},
        created_turn=state.turn,
        mind=state.rules.mind.provider,
    )
    state.agents[agent.id] = agent
    transition(agent, S.ACTIVE, state.turn)
    ctx.created += 1
    ctx.emit(EventType.AGENT_CREATED, f"{agent.name}, {agent.role}, {origin}", agent.id, generation=0, role=agent.role)
    return agent


# --- creation by agents ---------------------------------------------------------


def unit_cost(state: GameState, parent: Agent) -> Stock:
    """Creating gets dearer with population and with depth, which damps runaway growth."""
    r = state.rules.spawning
    factor = 1 + r.cost_growth_per_agent * len(state.living()) + r.cost_growth_per_depth * parent.generation
    cost = {Resource.FOOD: round(r.cost_food * factor, 1), Resource.WOOD: round(r.cost_wood * factor, 1)}
    return {k: v for k, v in cost.items() if v > 0}


def limits_for(state: GameState, agent: Agent, spawned_this_turn: int = 0) -> SpawnLimits:
    r = state.rules.spawning
    alive = len(state.living())
    children = sum(1 for c in agent.children if state.agents[c].alive)
    room = {
        "maximum recursion depth reached": r.max_depth - agent.generation,
        "population cap reached": r.max_agents - alive,
        "lifetime creation cap reached": r.max_total_created - len(state.agents),
        "already responsible for as many agents as allowed": r.max_children_per_agent - children,
        "too many agents created this turn": r.max_spawns_per_turn - spawned_this_turn,
    }
    blocked = next((why for why, left in room.items() if left <= 0), None)
    if not blocked and agent.last_spawn_turn is not None:
        wait = agent.last_spawn_turn + r.cooldown_turns - state.turn
        if wait > 0:
            blocked = f"must wait {wait} more turns"
    slots = min(left for why, left in room.items() if "depth" not in why)
    return SpawnLimits(
        allowed=blocked is None,
        blocked_by=blocked,
        slots=max(0, slots) if blocked is None else 0,
        unit_cost=unit_cost(state, agent),
        energy_cost=r.energy_cost,
        depth_left=max(0, r.max_depth - agent.generation),
    )


def check_blueprint(state: GameState, blueprint: AgentBlueprint) -> str | None:
    r = state.rules.spawning
    if any(not 0 <= v <= 1 for v in blueprint.skills.values()):
        return "skills must be between 0 and 1"
    if sum(blueprint.skills.values()) > r.skill_budget + 1e-6:
        return f"skills exceed the budget of {r.skill_budget:g}"
    if len(set(blueprint.tools)) != len(blueprint.tools) or len(blueprint.tools) > r.max_tools:
        return f"at most {r.max_tools} different tools"
    stocks = [blueprint.endowment, blueprint.task.reward if blueprint.task else {}]
    if any(v < 0 for stock in stocks for v in stock.values()):
        return "negative amounts"
    return None


def price(state: GameState, parent: Agent, action: Spawn) -> Stock:
    cost: Stock = {}
    for blueprint in action.blueprints:
        put(cost, unit_cost(state, parent))
        put(cost, blueprint.endowment)
        if blueprint.task:
            put(cost, blueprint.task.reward)
    return cost


def check_spawn(ctx: TurnContext, parent: Agent, action: Spawn) -> str | None:
    """Every reason a creation request can be refused."""
    state = ctx.state
    limits = limits_for(state, parent, ctx.spawns)
    count = len(action.blueprints)
    if not limits.allowed:
        return limits.blocked_by
    if count > limits.slots:
        return f"asked for {count} agents but only {limits.slots} more are allowed"
    for blueprint in action.blueprints:
        problem = check_blueprint(state, blueprint)
        if problem:
            return f"{blueprint.role}: {problem}"
    team = state.teams.get(parent.team_id or "")
    room = state.rules.spawning.max_team_size
    if action.placement == "my_team" and (len(team.members) if team else 1) + count > room:
        return f"the team would exceed {room} members"
    if action.placement == "new_team" and count + (0 if team and team.leader == parent.id else 1) > room:
        return f"the new team would exceed {room} members"
    cost = price(state, parent, action)
    if not can_afford(parent.inventory, cost):
        return f"cannot afford it: needs {fmt(cost)}, has {fmt(parent.inventory)}"
    if parent.energy < limits.energy_cost + 5:
        return "too tired"
    return None


def spawn(ctx: TurnContext, parent: Agent, action: Spawn) -> SpawnResult:
    """Create agents atomically: either every blueprint exists and is paid for, or nothing changed."""
    problem = check_spawn(ctx, parent, action)
    if problem:
        return SpawnResult(False, problem)

    state = ctx.state
    saved_parent = parent.model_copy(deep=True)
    saved_teams = {k: t.model_copy(deep=True) for k, t in state.teams.items()}
    saved_counters = dict(state.counters)
    saved_agents, saved_tasks = set(state.agents), set(state.tasks)
    saved_events, saved_created = len(ctx.events), ctx.created
    try:
        cost = price(state, parent, action)
        created = _create(ctx, parent, action, cost)
    except Exception as error:
        for name in Agent.model_fields:
            setattr(parent, name, getattr(saved_parent, name))
        state.teams = saved_teams
        state.counters = saved_counters
        for agent_id in set(state.agents) - saved_agents:
            del state.agents[agent_id]
        for task_id in set(state.tasks) - saved_tasks:
            del state.tasks[task_id]
        del ctx.events[saved_events:]
        ctx.created = saved_created
        return SpawnResult(False, f"creation failed and was rolled back: {error}")
    ctx.spawns += len(created)
    return SpawnResult(True, "", created, cost)


def _create(ctx: TurnContext, parent: Agent, action: Spawn, cost: Stock) -> list[Agent]:
    state, r = ctx.state, ctx.rules.spawning
    rng = ctx.rng(f"spawn/{parent.id}")
    take(parent.inventory, cost)
    parent.energy -= r.energy_cost
    parent.last_spawn_turn = state.turn

    team = state.teams.get(parent.team_id or "")
    lead_child = False
    if action.placement == "my_team" and team is None:
        first = action.blueprints[0]
        team = teams.create_team(ctx, parent, action.team_name or f"{parent.name}'s company",
                                 first.objective_title, first.objective)
    elif action.placement == "new_team":
        if team and team.leader == parent.id:
            lead_child = True  # the parent keeps its post; the first child leads the new team
        else:
            first = action.blueprints[0]
            team = teams.create_team(ctx, parent, action.team_name or f"{parent.name}'s crew",
                                     first.objective_title, first.objective, parent.team_id)
    elif action.placement == "independent":
        team = None

    created: list[Agent] = []
    for blueprint in action.blueprints:
        child = _instantiate(ctx, parent, blueprint, rng)
        created.append(child)
        if lead_child and len(created) == 1:
            assert team is not None
            team = teams.create_team(ctx, child, action.team_name or f"{child.name}'s crew",
                                     blueprint.objective_title, blueprint.objective, team.id)
        elif team:
            teams.join(ctx, team, child)
        if blueprint.task:
            _first_task(ctx, parent, child, blueprint)
    return created


def _instantiate(ctx: TurnContext, parent: Agent, blueprint: AgentBlueprint, rng: random.Random) -> Agent:
    state = ctx.state
    child = Agent(
        id=state.next_id("a"),
        name=new_name(state, rng),
        role=blueprint.role,
        generation=parent.generation + 1,
        parent_id=parent.id,
        created_turn=state.turn,
        personality=blueprint.personality.model_copy(),
        skills=dict(blueprint.skills),
        tools=list(blueprint.tools),
        pos=parent.pos,
        energy=state.rules.spawning.starting_energy,
        inventory={k: v for k, v in blueprint.endowment.items() if v > 0},
        mind=parent.mind,
    )
    # The creator hands over its charts and vouches for itself; everything else is learned.
    child.memory.known_map = parent.memory.known_map
    child.memory.nodes = {k: b.model_copy(update={"source": parent.id}) for k, b in parent.memory.nodes.items()}
    child.memory.sites = {k: b.model_copy() for k, b in parent.memory.sites.items()}
    child.memory.settlements = {k: b.model_copy() for k, b in parent.memory.settlements.items()}
    child.memory.trust = {parent.id: 0.35}
    child.objectives.append(
        Objective(id=state.next_id("o"), title=blueprint.objective_title, goal=blueprint.objective, priority=0.6,
                  origin="creator", created_turn=state.turn)
    )
    parent.memory.trust[child.id] = 0.3
    parent.children.append(child.id)
    parent.metrics.agents_created += 1
    state.agents[child.id] = child
    transition(child, S.ACTIVE, state.turn)
    ctx.created += 1
    ctx.emit(EventType.AGENT_CREATED, f"{parent.name} created {child.name}, {child.role}", child.id, parent.id,
             generation=child.generation, role=child.role, parent=parent.id)
    return child


def _first_task(ctx: TurnContext, parent: Agent, child: Agent, blueprint: AgentBlueprint) -> None:
    """The first task is an offer like any other: the new agent may refuse it."""
    spec = blueprint.task
    assert spec is not None
    state = ctx.state
    task = Task(
        id=state.next_id("k"), title=spec.title, goal=spec.goal, issuer=parent.id, assignee=child.id,
        team_id=child.team_id, parent_task=spec.parent_task, objective_id=spec.objective_id, reward=dict(spec.reward),
        escrow=dict(spec.reward), created_turn=state.turn, deadline=state.turn + spec.duration,
    )
    state.tasks[task.id] = task
    ctx.emit(EventType.TASK, f"{parent.name} asked {child.name} to: {task.title}", parent.id, child.id,
             team=task.team_id, task=task.id, status=task.status)


# --- endings ---------------------------------------------------------------------


def end(ctx: TurnContext, agent: Agent, to: AgentState, reason: str) -> None:
    """Move an agent to a terminal state and settle everything it leaves behind."""
    state = ctx.state
    if not agent.alive:
        return
    org_id = state.org_of(agent)
    transition(agent, to, state.turn)
    agent.ended_turn = state.turn
    agent.end_reason = reason
    ctx.ended += 1
    ctx.emit(EventType.AGENT_ENDED, f"{agent.name} {to.value}: {reason}", agent.id, team=agent.team_id, state=to,
             generation=agent.generation)

    for task in list(state.tasks.values()):
        if task.status in OPEN_TASK_STATES and task.assignee == agent.id:
            close_task(ctx, task, TaskStatus.FAILED, f"{agent.name} is gone")
        elif task.status in OPEN_TASK_STATES and task.issuer == agent.id:
            close_task(ctx, task, TaskStatus.CANCELLED, f"{agent.name} is gone")

    if agent.inventory:
        home = nearest_settlement(state.org_settlements(org_id), agent.pos)
        near = [a for a in state.living() if a.id != agent.id and distance(a.pos, agent.pos) <= 2
                and (a.id == agent.parent_id or (a.team_id and a.team_id == agent.team_id))]
        if home and distance(home.pos, agent.pos) <= 3:
            put(home.stock, agent.inventory)
        elif near:
            put(min(near, key=lambda a: a.id).inventory, agent.inventory)
        agent.inventory = {}

    teams.detach(ctx, agent, "", quiet=True)
    for child_id in agent.children:
        child = state.agents[child_id]
        if child.alive:
            ctx.feel(child_id, "creator_lost", f"{agent.name}, who created me, is gone", agent.id)
    if agent.parent_id and state.agents[agent.parent_id].alive:
        value = 0.5 if to == S.COMPLETED else -0.6
        ctx.feel(agent.parent_id, "child_ended", f"{agent.name} {to.value}: {reason}", agent.id, value)
