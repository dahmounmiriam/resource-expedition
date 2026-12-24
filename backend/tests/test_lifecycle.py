import pytest

from expedition.domain.enums import AgentState, EventType, TaskStatus
from expedition.domain.rules import Rules
from expedition.engine import lifecycle
from expedition.engine.context import TurnContext

from .helpers import C, R, T, add_agent, add_settlement, add_team, blank_world, blueprint, spawn_of


def ctx_with_parent(**limits):
    rules = Rules()
    for key, value in limits.items():
        setattr(rules.spawning, key, value)
    state = blank_world(rules)
    return TurnContext(state), add_agent(state, "a", inventory={R.FOOD: 200.0, R.WOOD: 200.0})


def test_agents_created_by_agents_can_create_agents():
    """A makes B, B makes D, D makes F: nothing about the chain is known in advance."""
    ctx, parent = ctx_with_parent()
    for generation in range(1, 5):
        result = lifecycle.spawn(ctx, parent, spawn_of(1))
        assert result.ok, result.reason
        child = result.created[0]
        assert (child.generation, child.parent_id) == (generation, parent.id)
        assert child.state == AgentState.ACTIVE
        child.inventory = {R.FOOD: 200.0, R.WOOD: 200.0}
        ctx.spawns = 0
        parent = child


def test_creator_pays_and_child_receives_what_it_was_promised():
    ctx, parent = ctx_with_parent()
    unit = lifecycle.unit_cost(ctx.state, parent)
    action = spawn_of(1)
    action.blueprints[0].endowment = {R.FOOD: 5.0}
    before = dict(parent.inventory)
    result = lifecycle.spawn(ctx, parent, action)
    assert result.created[0].inventory == {R.FOOD: 5.0}
    assert before[R.FOOD] - parent.inventory[R.FOOD] == pytest.approx(unit[R.FOOD] + 5)
    assert before[R.WOOD] - parent.inventory[R.WOOD] == pytest.approx(unit[R.WOOD])
    assert parent.energy == 100 - ctx.rules.spawning.energy_cost


@pytest.mark.parametrize(
    ("limits", "count", "reason"),
    [
        ({"max_depth": 0}, 1, "recursion depth"),
        ({"max_agents": 3}, 3, "only 2 more"),
        ({"max_total_created": 3}, 3, "only 2 more"),
        ({"max_children_per_agent": 1}, 2, "only 1 more"),
        ({"max_spawns_per_turn": 1}, 2, "only 1 more"),
        ({"max_team_size": 2}, 2, "exceed 2 members"),
        ({"cost_food": 500}, 1, "cannot afford"),
    ],
)
def test_limits_refuse_creation_and_change_nothing(limits, count, reason):
    ctx, parent = ctx_with_parent(**limits)
    before = ctx.state.model_dump_json()
    result = lifecycle.spawn(ctx, parent, spawn_of(count))
    assert not result.ok and reason in result.reason
    assert ctx.state.model_dump_json() == before


def test_cooldown_between_creations():
    ctx, parent = ctx_with_parent(cooldown_turns=3)
    assert lifecycle.spawn(ctx, parent, spawn_of(1)).ok
    ctx.spawns = 0
    assert "wait 3 more turns" in lifecycle.spawn(ctx, parent, spawn_of(1)).reason
    ctx.state.turn += 3
    assert lifecycle.spawn(ctx, parent, spawn_of(1)).ok


@pytest.mark.parametrize(
    "bad",
    [
        {"skills": {C.GATHERING: 1.0, C.SCOUTING: 1.0, C.COMBAT: 1.0}},
        {"skills": {C.GATHERING: 1.4}},
        {"tools": [T.AXE, T.SPEAR, T.COMPASS, T.PICKAXE]},
        {"endowment": {R.FOOD: -50.0}},
    ],
)
def test_blueprints_must_respect_the_budgets(bad):
    ctx, parent = ctx_with_parent()
    action = spawn_of(1)
    action.blueprints = [blueprint(**bad)]
    assert not lifecycle.spawn(ctx, parent, action).ok
    assert len(ctx.state.agents) == 1


def test_creation_is_atomic_when_something_breaks_midway(monkeypatch):
    ctx, parent = ctx_with_parent()
    before = ctx.state.model_dump_json()
    real, calls = lifecycle._instantiate, []

    def fails_on_second(*args):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("boom")
        return real(*args)

    monkeypatch.setattr(lifecycle, "_instantiate", fails_on_second)
    result = lifecycle.spawn(ctx, parent, spawn_of(3))
    assert not result.ok and "rolled back" in result.reason
    assert ctx.state.model_dump_json() == before
    assert ctx.events == [] and ctx.spawns == 0


def test_cost_grows_with_depth_and_population():
    ctx, parent = ctx_with_parent()
    shallow = lifecycle.unit_cost(ctx.state, parent)[R.FOOD]
    parent.generation = 3
    deep = lifecycle.unit_cost(ctx.state, parent)[R.FOOD]
    for i in range(10):
        add_agent(ctx.state, f"x{i}")
    assert shallow < deep < lifecycle.unit_cost(ctx.state, parent)[R.FOOD]


def test_first_task_is_an_offer_not_an_order():
    ctx, parent = ctx_with_parent()
    action = spawn_of(1)
    action.blueprints = [blueprint(task=True)]
    child = lifecycle.spawn(ctx, parent, action).created[0]
    task = next(iter(ctx.state.tasks.values()))
    assert (task.assignee, task.status) == (child.id, TaskStatus.OFFERED)


def test_a_member_who_creates_agents_leads_its_own_sub_team():
    ctx, parent = ctx_with_parent()
    worker = add_agent(ctx.state, "b", inventory={R.FOOD: 100.0, R.WOOD: 100.0})
    top = add_team(ctx, parent, worker)
    child = lifecycle.spawn(ctx, worker, spawn_of(1, placement="new_team")).created[0]
    crew = ctx.state.teams[child.team_id]
    assert crew.leader == worker.id and crew.parent_team == top.id
    assert ctx.state.org_of(child) == top.id


def test_lifecycle_rejects_illegal_transitions():
    ctx, agent = ctx_with_parent()
    with pytest.raises(lifecycle.IllegalTransition):
        lifecycle.transition(agent, AgentState.EVALUATING, 1)
    lifecycle.end(ctx, agent, AgentState.COMPLETED, "done")
    with pytest.raises(lifecycle.IllegalTransition):
        lifecycle.transition(agent, AgentState.ACTIVE, 1)


def test_ending_an_agent_settles_its_affairs():
    ctx, parent = ctx_with_parent()
    action = spawn_of(1)
    action.blueprints = [blueprint(task=True)]
    child = lifecycle.spawn(ctx, parent, action).created[0]
    team = ctx.state.teams[parent.team_id]
    home = add_settlement(ctx.state, team.id)
    carried = dict(parent.inventory)
    lifecycle.end(ctx, parent, AgentState.FAILED, "ran out of energy")
    assert home.stock == carried and parent.inventory == {}
    assert team.leader == child.id and team.members == [child.id]
    assert all(t.status == TaskStatus.CANCELLED for t in ctx.state.tasks.values())
    assert child.alive, "a creator's end does not end what it created"
    assert EventType.AGENT_ENDED in [e.type for e in ctx.events]
