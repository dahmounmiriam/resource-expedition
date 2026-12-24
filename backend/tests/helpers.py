"""Small worlds for tests, where every agent and place is put there on purpose."""

from __future__ import annotations

from expedition.agents.mind import AgentMind
from expedition.domain.actions import AgentBlueprint, Decision, Rest, Spawn, TaskSpec
from expedition.domain.enums import AgentState, Capability, GoalKind, Resource, Tool
from expedition.domain.models import Agent, GameState, Goal, ResourceNode, Settlement
from expedition.domain.rules import Rules
from expedition.engine import lifecycle, teams
from expedition.engine.context import TurnContext
from expedition.engine.engine import Engine, new_game

R, C, T, G = Resource, Capability, Tool, GoalKind


def blank_world(rules: Rules | None = None, seed: int = 1) -> GameState:
    rules = rules or Rules()
    rules.events.event_chance = 0
    rules.events.threat_chance = 0
    width, height = rules.world.width, rules.world.height
    return GameState(id="test", name="test", seed=seed, rules=rules, terrain=["." * width] * height)


def add_agent(state: GameState, agent_id: str, *, pos=(5, 5), generation=0, parent=None, inventory=None, energy=100,
              skills=None, tools=(), **traits) -> Agent:
    agent = Agent(id=agent_id, name=agent_id.upper(), role="Tester", generation=generation, parent_id=parent, pos=pos,
                  energy=energy, skills=skills or {C.GATHERING: 0.5}, tools=list(tools),
                  inventory=inventory if inventory is not None else {R.FOOD: 60.0, R.WOOD: 60.0})
    for name, value in traits.items():
        setattr(agent.personality, name, value)
    state.agents[agent_id] = agent
    if parent:
        state.agents[parent].children.append(agent_id)
    lifecycle.transition(agent, AgentState.ACTIVE, state.turn)
    return agent


def add_team(ctx: TurnContext, leader: Agent, *members: Agent, name="Team", parent=None):
    team = teams.create_team(ctx, leader, name, None, None, parent)
    for member in members:
        teams.join(ctx, team, member)
    return team


def add_node(state: GameState, kind: Resource, pos, amount=50.0) -> ResourceNode:
    node = ResourceNode(id=state.next_id("n"), kind=kind, pos=pos, amount=amount, capacity=amount)
    state.nodes[node.id] = node
    return node


def add_settlement(state: GameState, team_id: str, pos=(5, 5), **stock) -> Settlement:
    settlement = Settlement(id=state.next_id("s"), name="Home", pos=pos, team_id=team_id, founder="a",
                            stock={R(k): float(v) for k, v in stock.items()})
    state.settlements[settlement.id] = settlement
    return settlement


def blueprint(role="Miner", task=False, **changes) -> AgentBlueprint:
    goal = Goal(kind=G.GATHER, amount=10, resource=R.WOOD)
    fields = {
        "role": role, "skills": {C.GATHERING: 0.8, C.SCOUTING: 0.3}, "tools": [T.AXE], "objective_title": "Bring wood",
        "objective": goal, "task": TaskSpec(title="Bring wood", goal=goal) if task else None,
    }
    return AgentBlueprint(**(fields | changes))


def spawn_of(count=1, **changes) -> Spawn:
    return Spawn(blueprints=[blueprint(f"Worker {i}") for i in range(count)], **changes)


class ScriptedMind(AgentMind):
    """Agents rest unless a test says otherwise. Used to test the engine without the reasoner."""

    def __init__(self, plan=None) -> None:
        super().__init__()
        self.plan = plan or {}

    async def decide(self, obs):
        return self.plan.get(obs.me.id, Decision(primary=Rest()))


async def play(seed: int, turns: int, rules: Rules | None = None):
    """Play the real game with the built-in reasoner and return the state and every event."""
    state, events = new_game("g", "test", seed, rules)
    engine = Engine(AgentMind(state.rules.mind))
    log = list(events)
    for _ in range(turns):
        log += (await engine.step(state)).events
        if state.status == "finished":
            break
    return state, log
