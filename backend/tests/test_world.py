import pytest

from expedition.domain.enums import EventType, GameStatus, Outcome
from expedition.domain.models import distance
from expedition.domain.rules import Rules
from expedition.engine import environment, geography
from expedition.engine.context import TurnContext
from expedition.engine.engine import Engine, new_game

from .helpers import R, ScriptedMind, add_agent, add_node, add_settlement, add_team, blank_world, play


@pytest.mark.parametrize("key", sorted(environment.CATALOG))
def test_every_world_event_does_something(key):
    state = blank_world()
    ctx = TurnContext(state)
    a = add_agent(state, "a", energy=50)
    home = add_settlement(state, add_team(ctx, a).id, food=50)
    home.work = 10
    add_node(state, R.FOOD, (9, 9), 50).amount = 5
    before = state.model_dump_json(exclude={"counters"})
    assert environment.trigger(ctx, key, "operator")
    assert state.model_dump_json(exclude={"counters"}) != before
    assert ctx.events[-1].type == EventType.WORLD_EVENT and ctx.events[-1].data["source"] == "operator"


def test_a_newcomer_party_respects_the_population_cap():
    rules = Rules()
    rules.spawning.max_agents = 3
    state = blank_world(rules)
    add_agent(state, "a"), add_agent(state, "b")
    assert not environment.trigger(TurnContext(state), "landing")
    assert len(state.agents) == 2


def test_winter_raises_the_goal_for_this_game_only():
    state = blank_world()
    environment.trigger(TurnContext(state), "winter")
    assert state.current_stage().stock[R.FOOD] == 25
    assert state.rules.stages[0].stock[R.FOOD] == 20


def test_worlds_are_fair_and_varied():
    maps = set()
    for seed in range(12):
        state, _ = new_game("g", "g", seed)
        founders = list(state.agents.values())
        assert len({n.kind for n in state.nodes.values()}) == 4
        nearest = {k: min(distance(founders[0].pos, n.pos) for n in state.nodes.values() if n.kind == k)
                   for k in (R.FOOD, R.WOOD)}
        assert max(nearest.values()) <= 10
        for node in state.nodes.values():
            assert state.terrain[node.pos[1]][node.pos[0]] != "~"
            end, _ = geography.route(state, founders[0].pos, node.pos, 400)
            assert distance(end, node.pos) <= 1, "every resource can be reached"
        maps.add("".join(state.terrain))
    assert len(maps) == 12


async def test_meeting_the_goals_advances_stages_then_wins():
    state = blank_world()
    ctx = TurnContext(state)
    a = add_agent(state, "a")
    home = add_settlement(state, add_team(ctx, a).id, food=500, wood=500, ore=500, crystal=500)
    home.level = 4
    engine = Engine(ScriptedMind())
    for stage in (1, 2, 2):
        await engine.step(state)
        assert state.stage == stage
    assert (state.status, state.outcome, state.winners) == (GameStatus.FINISHED, Outcome.VICTORY, [home.team_id])
    turn = state.turn
    await engine.step(state)
    assert state.turn == turn


async def test_time_runs_out():
    rules = Rules(max_turns=5)
    state = blank_world(rules)
    add_agent(state, "a")
    engine = Engine(ScriptedMind())
    for _ in range(5):
        await engine.step(state)
    assert state.outcome == Outcome.TIMEOUT


async def test_a_whole_game_is_recursive_social_and_within_limits():
    """Nothing is scripted, so this checks what must hold and what should emerge, not a storyline."""
    state, log = await play(4, 90)
    rules = state.rules.spawning
    kinds = {e.type for e in log}
    assert {EventType.AGENT_CREATED, EventType.TEAM, EventType.MESSAGE, EventType.TASK} <= kinds

    creators = {a.parent_id for a in state.agents.values() if a.parent_id}
    assert any(state.agents[c].generation >= 1 for c in creators), "a created agent created agents"
    assert max(a.generation for a in state.agents.values()) >= 2

    assert max(s.alive for s in state.history) <= rules.max_agents
    assert len(state.agents) <= rules.max_total_created
    assert all(a.generation <= rules.max_depth for a in state.agents.values())
    assert all(len(t.members) <= rules.max_team_size for t in state.teams.values())
    assert not [e for e in log if e.type == EventType.LLM], "no mind failed"

    for agent in state.agents.values():
        assert all(v >= 0 for v in agent.inventory.values())
        if agent.team_id:
            assert agent.id in state.teams[agent.team_id].members
        if agent.parent_id:
            assert agent.id in state.agents[agent.parent_id].children
    for settlement in state.settlements.values():
        assert all(v >= 0 for v in settlement.stock.values())
    assert [e.seq for e in log] == list(range(1, len(log) + 1)), "no event is lost or repeated"


@pytest.mark.parametrize("limits", [
    {"max_depth": 0}, {"max_depth": 1}, {"max_agents": 5}, {"max_total_created": 6}, {"max_spawns_per_turn": 0},
])
async def test_limits_hold_over_a_whole_game(limits):
    rules = Rules()
    for key, value in limits.items():
        setattr(rules.spawning, key, value)
    state, _ = await play(4, 50, rules)
    spawned = [a for a in state.agents.values() if a.parent_id]
    assert all(a.generation <= rules.spawning.max_depth for a in state.agents.values())
    assert max(s.alive for s in state.history) <= rules.spawning.max_agents
    assert len(state.agents) <= rules.spawning.max_total_created
    if limits.get("max_depth") == 0 or limits.get("max_spawns_per_turn") == 0:
        assert spawned == []


async def test_nobody_alone_is_recorded_as_no_value_rather_than_zero():
    state = blank_world()
    a, b = add_agent(state, "a"), add_agent(state, "b")
    engine = Engine(ScriptedMind())
    await engine.step(state)
    assert (state.history[-1].team_rate, state.history[-1].solo_rate) == (None, 0)
    add_team(TurnContext(state), a, b)
    await engine.step(state)
    assert (state.history[-1].team_rate, state.history[-1].solo_rate) == (0, None)
