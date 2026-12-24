import pytest

from expedition.domain import actions as act
from expedition.domain.enums import AgentState, EventType, TaskStatus
from expedition.domain.models import Goal, Threat, total
from expedition.domain.rules import Rules
from expedition.engine import physical, social, teams  # noqa: F401
from expedition.engine.context import TurnContext
from expedition.engine.registry import execute, registered

from .helpers import C, G, R, T, add_agent, add_node, add_settlement, add_team, blank_world


@pytest.fixture
def ctx():
    return TurnContext(blank_world())


def test_every_action_has_a_check_and_an_effect():
    checks, effects = registered()
    assert checks == effects and len(checks) == 32


def test_refused_actions_change_nothing_but_are_recorded(ctx):
    agent = add_agent(ctx.state, "a", inventory={})
    node = add_node(ctx.state, R.CRYSTAL, (5, 6))
    ok, why = execute(ctx, agent, act.Gather(node_id=node.id))
    assert not ok and "pickaxe" in why
    assert node.amount == 50 and agent.inventory == {} and agent.metrics.invalid_actions == 1
    assert ctx.events[-1].type == EventType.ACTION_REJECTED


@pytest.mark.parametrize("action", [
    act.Gather(node_id="nope"), act.Move(target=(999, 0)), act.Build(settlement_id="nope"),
    act.Deposit(settlement_id="nope", items={R.FOOD: 1}), act.Give(to="a", items={R.FOOD: 1}),
    act.AnswerTask(task_id="nope", answer="accept"), act.LeaveTeam(), act.Secede(), act.DissolveTeam(),
    act.ProposeAlliance(to_team="nope"), act.Raid(settlement_id="nope"), act.Attack(threat_id="nope"),
    act.AnswerTrade(trade_id="nope", accept=True), act.ReviewAgent(agent_id="nope", verdict="release", rating=0),
])
def test_nonsense_is_refused_not_raised(ctx, action):
    agent = add_agent(ctx.state, "a")
    assert execute(ctx, agent, action)[0] is False


def test_nobody_can_create_goods_with_negative_amounts(ctx):
    a, b = add_agent(ctx.state, "a"), add_agent(ctx.state, "b")
    home = add_settlement(ctx.state, add_team(ctx, a, b).id, food=10)
    for action in (act.Give(to="b", items={R.FOOD: -5}), act.Deposit(settlement_id=home.id, items={R.FOOD: -5}),
                   act.Withdraw(settlement_id=home.id, items={R.FOOD: -5})):
        assert not execute(ctx, a, action)[0]


def test_goods_are_conserved_when_they_change_hands(ctx):
    a, b = add_agent(ctx.state, "a"), add_agent(ctx.state, "b")
    home = add_settlement(ctx.state, add_team(ctx, a, b).id, food=10)

    def everything():
        return total(a.inventory) + total(b.inventory) + total(home.stock)

    before = everything()
    assert execute(ctx, a, act.Give(to="b", items={R.FOOD: 7}))[0]
    assert execute(ctx, a, act.Deposit(settlement_id=home.id, items={R.WOOD: 9}))[0]
    b.inventory = {R.FOOD: 1.0}
    before = everything()
    assert execute(ctx, b, act.Withdraw(settlement_id=home.id, items={R.FOOD: 3}))[0]
    assert everything() == pytest.approx(before)


def test_stores_are_closed_to_outsiders_and_limited_for_members(ctx):
    a, b, stranger = (add_agent(ctx.state, i, inventory={}) for i in "abc")
    home = add_settlement(ctx.state, add_team(ctx, a, b).id, food=100)
    assert not execute(ctx, stranger, act.Withdraw(settlement_id=home.id, items={R.FOOD: 1}))[0]
    assert not execute(ctx, b, act.Withdraw(settlement_id=home.id, items={R.FOOD: 19}))[0]
    assert execute(ctx, b, act.Withdraw(settlement_id=home.id, items={R.FOOD: 10}))[0]
    assert not execute(ctx, b, act.Withdraw(settlement_id=home.id, items={R.FOOD: 8}))[0]


def offer(ctx, issuer, assignee, amount=6.0, reward=None, parent=None):
    spec = act.TaskSpec(title="Bring wood", goal=Goal(kind=G.GATHER, amount=amount, resource=R.WOOD),
                        reward=reward or {}, parent_task=parent)
    assert execute(ctx, issuer, act.OfferTask(assignee=assignee.id, spec=spec))[0]
    return list(ctx.state.tasks.values())[-1]


def test_an_agent_may_refuse_its_creator(ctx):
    boss = add_agent(ctx.state, "a")
    worker = add_agent(ctx.state, "b", parent="a", generation=1)
    task = offer(ctx, boss, worker, reward={R.FOOD: 5})
    assert boss.inventory[R.FOOD] == 55
    assert execute(ctx, worker, act.AnswerTask(task_id=task.id, answer="reject", reason="no"))[0]
    assert task.status == TaskStatus.REJECTED and boss.inventory[R.FOOD] == 60


def test_negotiating_a_price_then_getting_paid_on_delivery(ctx):
    boss, worker = add_agent(ctx.state, "a"), add_agent(ctx.state, "b")
    home = add_settlement(ctx.state, add_team(ctx, boss, worker).id)
    task = offer(ctx, boss, worker)
    assert execute(ctx, worker, act.AnswerTask(task_id=task.id, answer="counter", counter_reward={R.FOOD: 4}))[0]
    assert execute(ctx, boss, act.SettleCounter(task_id=task.id, accept=True))[0]
    assert task.status == TaskStatus.ACTIVE and task.escrow == {R.FOOD: 4}
    execute(ctx, worker, act.Deposit(settlement_id=home.id, items={R.WOOD: 6}))
    assert task.status == TaskStatus.COMPLETED
    assert worker.inventory[R.FOOD] == 64 and boss.inventory[R.FOOD] == 56
    assert boss.inbox[-1].kind == "report"


def test_work_flows_up_a_chain_of_delegation(ctx):
    """C works for B, who works for A. A sees progress although only C lifted anything."""
    a, b, c = (add_agent(ctx.state, i) for i in "abc")
    home = add_settlement(ctx.state, add_team(ctx, a, b, c).id)
    top = offer(ctx, a, b, 20)
    execute(ctx, b, act.AnswerTask(task_id=top.id, answer="accept"))
    part = offer(ctx, b, c, 8, parent=top.id)
    execute(ctx, c, act.AnswerTask(task_id=part.id, answer="accept"))
    execute(ctx, c, act.Deposit(settlement_id=home.id, items={R.WOOD: 8}))
    assert part.status == TaskStatus.COMPLETED
    assert top.status == TaskStatus.ACTIVE and top.progress == 8


def test_only_ones_own_task_can_be_split(ctx):
    a, b, c = (add_agent(ctx.state, i) for i in "abc")
    top = offer(ctx, a, b)
    spec = act.TaskSpec(title="x", goal=Goal(kind=G.EXPLORE, amount=5), parent_task=top.id)
    assert not execute(ctx, c, act.OfferTask(assignee="a", spec=spec))[0]


def test_secession_and_succession(ctx):
    a, b, c, d = (add_agent(ctx.state, i) for i in "abcd")
    top = add_team(ctx, a, b)
    crew = add_team(ctx, c, d, name="Crew", parent=top.id)
    assert ctx.state.org_of(d) == top.id
    assert execute(ctx, c, act.Secede(reason="freedom"))[0]
    assert ctx.state.org_of(d) == crew.id
    execute(ctx, a, act.LeaveTeam())
    assert top.leader == b.id


def test_dissolving_a_team_returns_members_to_the_parent_team(ctx):
    a, b, c = (add_agent(ctx.state, i) for i in "abc")
    top = add_team(ctx, a)
    crew = add_team(ctx, b, c, name="Crew", parent=top.id)
    assert execute(ctx, b, act.DissolveTeam())[0]
    assert not crew.active and set(top.members) == {"a", "b", "c"}


def test_joining_brings_a_leaders_whole_team_but_never_forms_a_loop(ctx):
    a, b, c, d = (add_agent(ctx.state, i) for i in "abcd")
    one, two = add_team(ctx, a, b), add_team(ctx, c, d, name="Two")
    home = add_settlement(ctx.state, two.id)
    execute(ctx, a, act.InviteAgent(agent_id="c"))
    assert execute(ctx, c, act.AnswerInvite(invite_id=next(iter(ctx.state.invites)), accept=True))[0]
    assert two.parent_team == one.id and home.team_id == one.id
    execute(ctx, c, act.InviteAgent(agent_id="a"))
    assert not execute(ctx, a, act.AnswerInvite(invite_id=next(iter(ctx.state.invites)), accept=True))[0]
    assert ctx.state.org_of(d) == one.id


def two_orgs(ctx):
    a, b = add_agent(ctx.state, "a"), add_agent(ctx.state, "b", pos=(15, 5))
    one, two = add_team(ctx, a, name="One"), add_team(ctx, b, name="Two")
    return a, b, one, two, add_settlement(ctx.state, one.id, food=50), add_settlement(ctx.state, two.id, (15, 5), ore=50)


def test_trade_between_organizations(ctx):
    a, b, one, two, here, there = two_orgs(ctx)
    assert execute(ctx, a, act.ProposeTrade(to_team=two.id, give={R.FOOD: 20}, want={R.ORE: 10}))[0]
    assert execute(ctx, b, act.AnswerTrade(trade_id=next(iter(ctx.state.trades)), accept=True))[0]
    assert here.stock == {R.FOOD: 30, R.ORE: 9.5} and there.stock == {R.ORE: 40, R.FOOD: 19}


def test_allies_cannot_raid_each_other_but_rivals_can(ctx):
    a, b, one, two, here, there = two_orgs(ctx)
    a.pos, a.skills, a.tools, a.inventory = (15, 6), {C.COMBAT: 1.0}, [T.SPEAR], {}
    assert execute(ctx, a, act.ProposeAlliance(to_team=two.id))[0]
    proposal = next(iter(ctx.state.proposals))
    assert execute(ctx, b, act.AnswerAlliance(proposal_id=proposal, accept=True))[0]
    assert ctx.state.allies(one.id) == {two.id}
    assert execute(ctx, a, act.Raid(settlement_id=there.id)) == (False, "we are allied")
    execute(ctx, b, act.BreakAlliance(alliance_id=next(iter(ctx.state.alliances))))
    assert execute(ctx, a, act.Raid(settlement_id=there.id))[0]
    assert total(there.stock) + a.carrying() == pytest.approx(50)
    assert any(x.kind == "raided" for x in ctx.experiences["b"])


def test_raids_can_be_switched_off():
    rules = Rules()
    rules.social.allow_raids = False
    ctx = TurnContext(blank_world(rules))
    a, _, _, _, _, there = two_orgs(ctx)
    a.pos = (15, 6)
    assert "not allowed" in execute(ctx, a, act.Raid(settlement_id=there.id))[1]


def test_release_policy_decides_what_release_means(ctx):
    boss, worker = add_agent(ctx.state, "a"), add_agent(ctx.state, "b", parent="a", generation=1)
    add_team(ctx, boss, worker)
    review = act.ReviewAgent(agent_id="b", verdict="release", rating=0.1)
    assert execute(ctx, boss, review)[0]
    assert worker.alive and worker.team_id is None
    ctx.rules.termination.release_policy = "terminate"
    execute(ctx, boss, review)
    assert worker.state == AgentState.TERMINATED


def test_building_spends_stores_once_and_raises_the_level(ctx):
    a = add_agent(ctx.state, "a", tools=[T.TOOLKIT], skills={C.BUILDING: 1.0})
    home = add_settlement(ctx.state, add_team(ctx, a).id, wood=30, ore=10)
    for _ in range(4):
        assert execute(ctx, a, act.Build(settlement_id=home.id))[0]
    assert home.level == 2 and home.stock == {R.WOOD: 4, R.ORE: 2}
    assert "lack" in execute(ctx, a, act.Build(settlement_id=home.id))[1]


def test_a_site_needs_more_than_one_mind(ctx):
    from expedition.domain.models import Site

    ctx.state.sites["x"] = Site(id="x", name="Vault", pos=(5, 5), capability=C.STRATEGY, effort=4, crew=2,
                                reward={R.CRYSTAL: 10})
    a, b = add_agent(ctx.state, "a", inventory={}), add_agent(ctx.state, "b", inventory={})
    for _ in range(8):
        execute(ctx, a, act.WorkSite(site_id="x"))
    assert ctx.state.sites["x"].done_turn is None
    execute(ctx, b, act.WorkSite(site_id="x"))
    assert ctx.state.sites["x"].done_turn == 0
    assert a.inventory[R.CRYSTAL] + b.inventory[R.CRYSTAL] == pytest.approx(10, abs=0.1)


def test_threats_can_be_driven_off(ctx):
    a = add_agent(ctx.state, "a", skills={C.COMBAT: 1.0}, tools=[T.SPEAR])
    ctx.state.threats["t"] = Threat(id="t", name="Pack", pos=(5, 6), hp=1, strength=8)
    assert execute(ctx, a, act.Attack(threat_id="t"))[0]
    assert ctx.state.threats == {}


def test_intel_spreads_what_the_sender_believes(ctx):
    from expedition.engine.engine import Engine
    from expedition.engine.perception import sense

    a, b = add_agent(ctx.state, "a"), add_agent(ctx.state, "b", pos=(20, 12))
    add_team(ctx, a, b)
    node = add_node(ctx.state, R.ORE, (5, 6))
    sense(ctx, a)
    assert node.id not in b.memory.nodes
    execute(ctx, a, act.Say(channel="team", kind="intel", text="ore here"))
    node.amount = 3  # the world moves on; the message does not
    Engine._absorb_messages(b)
    assert b.memory.nodes[node.id].amount == 50 and b.memory.nodes[node.id].source == "a"
