"""Minor actions: exchanging goods, words, work and allegiance."""

from __future__ import annotations

from ..domain.actions import (
    AnswerAlliance,
    AnswerInvite,
    AnswerTask,
    AnswerTrade,
    BreakAlliance,
    CreateTeam,
    Deposit,
    DissolveTeam,
    Eat,
    Give,
    InviteAgent,
    LeaveTeam,
    OfferTask,
    ProposeAlliance,
    ProposeTrade,
    ReviewAgent,
    Say,
    Secede,
    SetTeamObjective,
    SettleCounter,
    Withdraw,
)
from ..domain.enums import AgentState, EventType, GoalKind, Resource, TaskStatus
from ..domain.models import (
    Agent,
    Alliance,
    AllianceProposal,
    GameState,
    Invite,
    Message,
    Objective,
    Settlement,
    Stock,
    Task,
    Team,
    Trade,
    distance,
    total,
)
from . import lifecycle, perception, teams
from .context import TurnContext, can_afford, fmt, put, take
from .registry import check, effect
from .work import close_task, credit, deliver, notify


def _bad_amounts(items: Stock) -> str | None:
    if not items or any(v <= 0 for v in items.values()):
        return "amounts must be positive"
    return None


def _living(state: GameState, agent_id: str | None) -> Agent | None:
    agent = state.agents.get(agent_id or "")
    return agent if agent and agent.alive else None


def _led_org(state: GameState, agent: Agent) -> Team | None:
    """The organization this agent speaks for, if any."""
    team = state.teams.get(agent.team_id or "")
    if team and team.leader == agent.id and state.org_of_team(team.id) == team.id:
        return team
    return None


def _store(state: GameState, org_id: str) -> Settlement | None:
    owned = state.org_settlements(org_id)
    return max(owned, key=lambda s: (total(s.stock), s.id)) if owned else None


# --- goods -------------------------------------------------------------------


@check("eat")
def _(ctx: TurnContext, agent: Agent, a: Eat) -> str | None:
    return None if agent.inventory.get(Resource.FOOD, 0) >= 0.1 else "no food to eat"


@effect("eat")
def _(ctx: TurnContext, agent: Agent, a: Eat) -> str:
    economy = ctx.rules.economy
    room = (economy.max_energy - agent.energy) / economy.food_energy
    amount = round(min(a.amount, agent.inventory[Resource.FOOD], max(0.1, room)), 2)
    take(agent.inventory, {Resource.FOOD: amount})
    agent.energy = min(economy.max_energy, agent.energy + amount * economy.food_energy)
    ctx.consumed += amount
    return f"ate {amount:g} food"


@check("deposit")
def _(ctx: TurnContext, agent: Agent, a: Deposit) -> str | None:
    settlement = ctx.state.settlements.get(a.settlement_id)
    if not settlement:
        return "no such settlement"
    org = ctx.state.org_of(agent)
    if settlement.team_id != org and settlement.team_id not in ctx.state.allies(org):
        return "that settlement belongs to others"
    if distance(settlement.pos, agent.pos) > 1:
        return "too far away"
    return _bad_amounts(a.items) or (None if can_afford(agent.inventory, a.items) else "not carrying that much")


@effect("deposit")
def _(ctx: TurnContext, agent: Agent, a: Deposit) -> str:
    settlement = ctx.state.settlements[a.settlement_id]
    take(agent.inventory, a.items)
    put(settlement.stock, a.items)
    amount = total(a.items)
    agent.metrics.deposited = round(agent.metrics.deposited + amount, 2)
    ctx.score(agent, amount * ctx.rules.scoring.deposit)
    for kind, count in a.items.items():
        credit(ctx, agent, GoalKind.GATHER, count, resource=kind)
    ctx.emit(EventType.RESOURCE, f"{agent.name} delivered {fmt(a.items)} to {settlement.name}", agent.id,
             team=agent.team_id, settlement=settlement.id, items=a.items, flow="deposit")
    return f"delivered {fmt(a.items)}"


@check("withdraw")
def _(ctx: TurnContext, agent: Agent, a: Withdraw) -> str | None:
    settlement = ctx.state.settlements.get(a.settlement_id)
    if not settlement:
        return "no such settlement"
    if settlement.team_id is None or settlement.team_id != ctx.state.org_of(agent):
        return "those stores are not ours"
    if distance(settlement.pos, agent.pos) > 1:
        return "too far away"
    if _bad_amounts(a.items):
        return _bad_amounts(a.items)
    if not can_afford(settlement.stock, a.items):
        return "the stores are short"
    allowance = ctx.rules.economy.withdraw_allowance
    leader = ctx.state.teams[settlement.team_id].leader == agent.id
    if not leader and ctx.withdrawn[agent.id] + total(a.items) > allowance + 1e-6:
        return f"members may take at most {allowance:g} per turn"
    if agent.carrying() + total(a.items) > perception.capacity(ctx.state, agent) + 0.01:
        return "cannot carry that much"
    return None


@effect("withdraw")
def _(ctx: TurnContext, agent: Agent, a: Withdraw) -> str:
    settlement = ctx.state.settlements[a.settlement_id]
    take(settlement.stock, a.items)
    put(agent.inventory, a.items)
    ctx.withdrawn[agent.id] += total(a.items)
    ctx.emit(EventType.RESOURCE, f"{agent.name} drew {fmt(a.items)} from {settlement.name}", agent.id,
             team=agent.team_id, settlement=settlement.id, items=a.items, flow="withdraw")
    return f"drew {fmt(a.items)}"


@check("give")
def _(ctx: TurnContext, agent: Agent, a: Give) -> str | None:
    other = _living(ctx.state, a.to)
    if not other or other.id == agent.id:
        return "nobody to give to"
    if distance(other.pos, agent.pos) > 2:
        return "too far away"
    return _bad_amounts(a.items) or (None if can_afford(agent.inventory, a.items) else "not carrying that much")


@effect("give")
def _(ctx: TurnContext, agent: Agent, a: Give) -> str:
    other = ctx.state.agents[a.to]
    take(agent.inventory, a.items)
    put(other.inventory, a.items)
    ctx.emit(EventType.RESOURCE, f"{agent.name} gave {fmt(a.items)} to {other.name}", agent.id, other.id,
             team=agent.team_id, items=a.items, flow="gift")
    ctx.feel(other.id, "gift", f"{agent.name} gave me {fmt(a.items)}", agent.id, total(a.items))
    return f"gave {fmt(a.items)} to {other.name}"


# --- words -------------------------------------------------------------------


@check("say")
def _(ctx: TurnContext, agent: Agent, a: Say) -> str | None:
    if a.channel == "direct" and not _living(ctx.state, a.to):
        return "nobody there"
    if a.channel == "team" and not agent.team_id:
        return "not in a team"
    return None


@effect("say")
def _(ctx: TurnContext, agent: Agent, a: Say) -> str:
    state = ctx.state
    message = Message(id=state.next_id("m"), turn=state.turn, sender=agent.id, channel=a.channel, to=a.to,
                      kind=a.kind, text=a.text)
    if a.channel == "direct":
        recipients = [a.to or ""]
    elif a.channel == "team":
        team = state.teams[agent.team_id or ""]
        recipients = list(team.members)
        recipients += [t.leader for t in state.teams.values() if t.active and t.parent_team == team.id]
        if team.parent_team and state.teams[team.parent_team].active:
            recipients.append(state.teams[team.parent_team].leader)
        message.to = team.id
    else:
        recipients = [x.id for x in state.living()]
    if a.kind == "intel":
        # Knowledge travels with the message: what the sender believes, not what is true.
        fresh = sorted(agent.memory.nodes.values(), key=lambda b: (-b.seen_turn, b.id))
        message.intel = [b.model_copy(update={"source": agent.id}) for b in fresh[:14]]
        if a.channel != "broadcast":
            message.charts = agent.memory.known_map
    deliver(ctx, message, sorted(set(recipients) - {agent.id}))
    agent.metrics.messages_sent += 1
    listener = {"direct": ctx.name(a.to), "team": ctx.team_name(agent.team_id), "broadcast": "everyone"}[a.channel]
    ctx.emit(EventType.MESSAGE, a.text, agent.id, a.to if a.channel == "direct" else None, team=agent.team_id,
             channel=a.channel, kind=a.kind, reports=len(message.intel), listener=listener)
    return f"told {listener}"


# --- delegation -----------------------------------------------------------------


@check("offer_task")
def _(ctx: TurnContext, agent: Agent, a: OfferTask) -> str | None:
    other = _living(ctx.state, a.assignee)
    if not other or other.id == agent.id:
        return "nobody to ask"
    if any(v < 0 for v in a.spec.reward.values()):
        return "negative reward"
    if a.spec.reward and not can_afford(agent.inventory, a.spec.reward):
        return "cannot cover the promised reward"
    if a.spec.parent_task:
        parent = ctx.state.tasks.get(a.spec.parent_task)
        if not parent or parent.assignee != agent.id:
            return "only one's own task can be split"
    return None


@effect("offer_task")
def _(ctx: TurnContext, agent: Agent, a: OfferTask) -> str:
    state = ctx.state
    reward = {k: v for k, v in a.spec.reward.items() if v > 0}
    take(agent.inventory, reward)
    task = Task(
        id=state.next_id("k"), title=a.spec.title, goal=a.spec.goal, issuer=agent.id, assignee=a.assignee,
        team_id=agent.team_id, parent_task=a.spec.parent_task, objective_id=a.spec.objective_id, reward=reward,
        escrow=dict(reward), created_turn=state.turn, deadline=state.turn + a.spec.duration,
    )
    state.tasks[task.id] = task
    ctx.emit(EventType.TASK, f"{agent.name} asked {ctx.name(a.assignee)} to: {task.title}", agent.id, a.assignee,
             team=task.team_id, task=task.id, status=task.status, reward=reward)
    return f"asked {ctx.name(a.assignee)}"


@check("answer_task")
def _(ctx: TurnContext, agent: Agent, a: AnswerTask) -> str | None:
    task = ctx.state.tasks.get(a.task_id)
    if not task or task.assignee != agent.id or task.status != TaskStatus.OFFERED:
        return "no such offer"
    if a.answer == "counter" and _bad_amounts(a.counter_reward):
        return "a counter-offer needs a price"
    return None


@effect("answer_task")
def _(ctx: TurnContext, agent: Agent, a: AnswerTask) -> str:
    task = ctx.state.tasks[a.task_id]
    issuer = ctx.name(task.issuer)
    if a.answer == "accept":
        task.status = TaskStatus.ACTIVE
        ctx.emit(EventType.TASK, f"{agent.name} accepted “{task.title}”", agent.id, task.issuer, team=task.team_id,
                 task=task.id, status=task.status)
        ctx.feel(task.issuer, "delegate_accepted", f"{agent.name} took on {task.title}", agent.id, 0.3)
        return f"accepted {task.title}"
    if a.answer == "counter":
        task.status = TaskStatus.COUNTERED
        task.reward = dict(a.counter_reward)
        task.trail.append(f"{agent.name} asked for {fmt(a.counter_reward)}")
        ctx.emit(EventType.NEGOTIATION, f"{agent.name} would do “{task.title}” for {fmt(a.counter_reward)}"
                 + (f": {a.reason}" if a.reason else ""), agent.id, task.issuer, team=task.team_id, task=task.id)
        return f"countered {issuer}"
    agent.metrics.tasks_rejected += 1
    task.trail.append(f"{agent.name} refused: {a.reason}")
    ctx.feel(task.issuer, "delegate_refused", f"{agent.name} refused {task.title}: {a.reason}", agent.id, -0.4)
    close_task(ctx, task, TaskStatus.REJECTED, a.reason or f"{agent.name} declined")
    return f"refused {issuer}"


@check("settle_counter")
def _(ctx: TurnContext, agent: Agent, a: SettleCounter) -> str | None:
    task = ctx.state.tasks.get(a.task_id)
    if not task or task.issuer != agent.id or task.status != TaskStatus.COUNTERED:
        return "no such counter-offer"
    if a.accept:
        funds = dict(agent.inventory)
        put(funds, task.escrow)
        if not can_afford(funds, task.reward):
            return "cannot cover the price"
    return None


@effect("settle_counter")
def _(ctx: TurnContext, agent: Agent, a: SettleCounter) -> str:
    task = ctx.state.tasks[a.task_id]
    if not a.accept:
        ctx.feel(task.assignee, "counter_refused", f"{agent.name} would not pay for {task.title}", agent.id, -0.5)
        close_task(ctx, task, TaskStatus.CANCELLED, a.reason or "no agreement on the price")
        return "declined the price"
    put(agent.inventory, task.escrow)
    take(agent.inventory, task.reward)
    task.escrow = dict(task.reward)
    task.status = TaskStatus.ACTIVE
    task.trail.append(f"{agent.name} agreed to {fmt(task.reward)}")
    for party in (agent.id, task.assignee):
        ctx.state.agents[party].metrics.agreements += 1
        ctx.score(ctx.state.agents[party], 1)
    ctx.emit(EventType.NEGOTIATION, f"{agent.name} and {ctx.name(task.assignee)} agreed on {fmt(task.reward)} for "
             f"“{task.title}”", agent.id, task.assignee, team=task.team_id, task=task.id, agreed=True)
    ctx.feel(task.assignee, "counter_accepted", f"{agent.name} met my price", agent.id, 0.8)
    return "agreed on a price"


# --- teams --------------------------------------------------------------------------


@check("create_team")
def _(ctx: TurnContext, agent: Agent, a: CreateTeam) -> str | None:
    team = ctx.state.teams.get(agent.team_id or "")
    if team and team.leader == agent.id:
        return "already leading a team"
    return None


@effect("create_team")
def _(ctx: TurnContext, agent: Agent, a: CreateTeam) -> str:
    team = teams.create_team(ctx, agent, a.name, a.objective_title, a.objective)
    for other_id in a.invite:
        _invite(ctx, agent, team, other_id)
    return f"formed {team.name}"


def _invite(ctx: TurnContext, agent: Agent, team: Team, other_id: str) -> bool:
    other = _living(ctx.state, other_id)
    if not other or other.team_id == team.id:
        return False
    if any(i.team_id == team.id and i.agent_id == other_id for i in ctx.state.invites.values()):
        return False
    invite = Invite(id=ctx.state.next_id("i"), team_id=team.id, inviter=agent.id, agent_id=other_id,
                    expires=ctx.state.turn + ctx.rules.social.offer_expiry_turns)
    ctx.state.invites[invite.id] = invite
    ctx.emit(EventType.NEGOTIATION, f"{agent.name} invited {other.name} to {team.name}", agent.id, other_id,
             team=team.id, invite=invite.id)
    return True


@check("invite")
def _(ctx: TurnContext, agent: Agent, a: InviteAgent) -> str | None:
    team = ctx.state.teams.get(agent.team_id or "")
    other = _living(ctx.state, a.agent_id)
    if not team or team.leader != agent.id:
        return "only a leader can invite"
    if not other or other.team_id == team.id:
        return "nobody to invite"
    if len(team.members) >= ctx.rules.spawning.max_team_size:
        return "the team is full"
    return None


@effect("invite")
def _(ctx: TurnContext, agent: Agent, a: InviteAgent) -> str:
    sent = _invite(ctx, agent, ctx.state.teams[agent.team_id or ""], a.agent_id)
    return f"invited {ctx.name(a.agent_id)}" if sent else "already invited"


@check("answer_invite")
def _(ctx: TurnContext, agent: Agent, a: AnswerInvite) -> str | None:
    invite = ctx.state.invites.get(a.invite_id)
    if not invite or invite.agent_id != agent.id or not ctx.state.teams[invite.team_id].active:
        return "the invitation is no longer open"
    if a.accept and agent.team_id and ctx.state.org_of_team(invite.team_id) == agent.team_id:
        return "that team already belongs to my organization"
    if a.accept and len(ctx.state.teams[invite.team_id].members) >= ctx.rules.spawning.max_team_size:
        return "the team is full"
    return None


@effect("answer_invite")
def _(ctx: TurnContext, agent: Agent, a: AnswerInvite) -> str:
    invite = ctx.state.invites.pop(a.invite_id)
    team = ctx.state.teams[invite.team_id]
    if not a.accept:
        ctx.emit(EventType.NEGOTIATION, f"{agent.name} declined to join {team.name}"
                 + (f": {a.reason}" if a.reason else ""), agent.id, invite.inviter, team=team.id, agreed=False)
        ctx.feel(invite.inviter, "invite_declined", f"{agent.name} declined to join", agent.id, -0.2)
        return f"declined {team.name}"
    own = ctx.state.teams.get(agent.team_id or "")
    if own and own.leader == agent.id and ctx.state.org_of_team(own.id) == own.id and len(own.members) > 1:
        # A leader brings the whole team along: two organizations merge.
        own.parent_team = team.id
        for settlement in ctx.state.settlements.values():
            if settlement.team_id == own.id:
                settlement.team_id = ctx.state.org_of_team(team.id)
        for alliance_id, alliance in list(ctx.state.alliances.items()):
            if own.id in alliance.teams:
                del ctx.state.alliances[alliance_id]
        ctx.emit(EventType.TEAM, f"{own.name} merged into {team.name}", agent.id, invite.inviter, team=team.id,
                 change="merged", merged=own.id)
    else:
        teams.join(ctx, team, agent, a.reason)
    ctx.feel(invite.inviter, "invite_accepted", f"{agent.name} joined us", agent.id, 0.5)
    return f"joined {team.name}"


@check("leave_team")
def _(ctx: TurnContext, agent: Agent, a: LeaveTeam) -> str | None:
    return None if agent.team_id else "not in a team"


@effect("leave_team")
def _(ctx: TurnContext, agent: Agent, a: LeaveTeam) -> str:
    leader = ctx.state.teams[agent.team_id or ""].leader
    teams.detach(ctx, agent, f"({a.reason})" if a.reason else "")
    if leader != agent.id:
        ctx.feel(leader, "member_left", f"{agent.name} left: {a.reason}", agent.id, -0.5)
    return "left the team"


@check("secede")
def _(ctx: TurnContext, agent: Agent, a: Secede) -> str | None:
    team = ctx.state.teams.get(agent.team_id or "")
    if not ctx.rules.social.allow_secession:
        return "secession is not allowed in this game"
    if not team or team.leader != agent.id or not team.parent_team:
        return "only the leader of a sub-team can secede"
    return None


@effect("secede")
def _(ctx: TurnContext, agent: Agent, a: Secede) -> str:
    team = ctx.state.teams[agent.team_id or ""]
    teams.secede(ctx, team, a.reason or "its leader wanted independence")
    return f"{team.name} is independent"


@check("dissolve_team")
def _(ctx: TurnContext, agent: Agent, a: DissolveTeam) -> str | None:
    team = ctx.state.teams.get(agent.team_id or "")
    return None if team and team.leader == agent.id else "only a leader can dissolve a team"


@effect("dissolve_team")
def _(ctx: TurnContext, agent: Agent, a: DissolveTeam) -> str:
    team = ctx.state.teams[agent.team_id or ""]
    teams.dissolve(ctx, team, a.reason or f"{agent.name} disbanded it")
    return f"dissolved {team.name}"


@check("set_team_objective")
def _(ctx: TurnContext, agent: Agent, a: SetTeamObjective) -> str | None:
    team = ctx.state.teams.get(agent.team_id or "")
    return None if team and team.leader == agent.id else "only a leader can set the team's objective"


@effect("set_team_objective")
def _(ctx: TurnContext, agent: Agent, a: SetTeamObjective) -> str:
    team = ctx.state.teams[agent.team_id or ""]
    team.objective = Objective(id=ctx.state.next_id("o"), title=a.title, goal=a.goal, origin="leader",
                               created_turn=ctx.state.turn)
    ctx.emit(EventType.TEAM, f"{agent.name} set a new objective for {team.name}: {a.title}", agent.id, team=team.id,
             change="objective")
    return f"set the team objective: {a.title}"


# --- reviews ----------------------------------------------------------------------------


@check("review")
def _(ctx: TurnContext, agent: Agent, a: ReviewAgent) -> str | None:
    other = _living(ctx.state, a.agent_id)
    if not other:
        return "nobody to review"
    team = ctx.state.teams.get(agent.team_id or "")
    theirs = ctx.state.teams.get(other.team_id or "")
    reports = theirs and team and (theirs.id == team.id or (theirs.parent_team == team.id and theirs.leader == other.id))
    if other.parent_id != agent.id and not (team and team.leader == agent.id and reports):
        return "not its creator or leader"
    if a.verdict == "modify" and not (a.new_role or a.new_objective):
        return "no change given"
    return None


@effect("review")
def _(ctx: TurnContext, agent: Agent, a: ReviewAgent) -> str:
    state = ctx.state
    other = state.agents[a.agent_id]
    ctx.emit(EventType.REVIEW, f"{agent.name} reviewed {other.name} ({a.rating:.0%}): {a.verdict}"
             + (f". {a.note}" if a.note else ""), agent.id, other.id, team=agent.team_id, verdict=a.verdict,
             rating=a.rating)
    ctx.feel(other.id, "reviewed", f"{agent.name} rated my work {a.rating:.0%}", agent.id, a.rating * 2 - 1)
    ctx.feel(agent.id, "review_given", f"I rated {other.name} {a.rating:.0%}", other.id, a.rating * 2 - 1)
    if a.verdict == "modify":
        if a.new_role:
            other.role = a.new_role
        if a.new_objective and a.new_objective_title:
            for objective in other.objectives:
                if objective.origin == "creator" and objective.status == "open":
                    objective.status = "dropped"
            other.objectives.append(Objective(id=state.next_id("o"), title=a.new_objective_title,
                                              goal=a.new_objective, priority=0.55, origin="creator",
                                              created_turn=state.turn))
        return f"gave {other.name} a new brief"
    if a.verdict == "release":
        if ctx.rules.termination.release_policy == "terminate":
            lifecycle.end(ctx, other, AgentState.TERMINATED, f"dismissed by {agent.name}")
        elif other.team_id and other.team_id == agent.team_id:
            teams.detach(ctx, other, f"(released by {agent.name})")
        ctx.feel(other.id, "released", f"{agent.name} let me go", agent.id, -1)
        return f"released {other.name}"
    return f"kept {other.name}"


# --- between organizations -----------------------------------------------------------------


@check("propose_trade")
def _(ctx: TurnContext, agent: Agent, a: ProposeTrade) -> str | None:
    state = ctx.state
    org = _led_org(state, agent)
    if not ctx.rules.social.allow_trade:
        return "trade is not allowed in this game"
    if not org:
        return "only the head of an organization can trade for it"
    if a.to_team == org.id or a.to_team not in {t.id for t in state.organizations()}:
        return "no such organization"
    if _bad_amounts(a.give) or _bad_amounts(a.want):
        return "amounts must be positive"
    ours, theirs = _store(state, org.id), _store(state, a.to_team)
    if not ours or not theirs:
        return "both sides need a settlement to trade through"
    if not can_afford(ours.stock, a.give):
        return "our stores cannot cover that"
    if any(t.from_team == org.id and t.to_team == a.to_team for t in state.trades.values()):
        return "an offer is already open"
    return None


@effect("propose_trade")
def _(ctx: TurnContext, agent: Agent, a: ProposeTrade) -> str:
    state = ctx.state
    org = _led_org(state, agent)
    assert org
    trade = Trade(id=state.next_id("x"), from_team=org.id, to_team=a.to_team, give=a.give, want=a.want,
                  expires=state.turn + ctx.rules.social.offer_expiry_turns)
    state.trades[trade.id] = trade
    ctx.emit(EventType.NEGOTIATION, f"{org.name} offered {ctx.team_name(a.to_team)} {fmt(a.give)} for {fmt(a.want)}",
             agent.id, state.teams[a.to_team].leader, team=org.id, trade=trade.id)
    return f"offered {fmt(a.give)} for {fmt(a.want)}"


@check("answer_trade")
def _(ctx: TurnContext, agent: Agent, a: AnswerTrade) -> str | None:
    state = ctx.state
    trade = state.trades.get(a.trade_id)
    org = _led_org(state, agent)
    if not trade or not org or trade.to_team != org.id:
        return "no such offer"
    if a.accept:
        ours, theirs = _store(state, org.id), _store(state, trade.from_team)
        if not ours or not theirs:
            return "both sides need a settlement"
        if not can_afford(ours.stock, trade.want):
            return "our stores cannot cover that"
        if not can_afford(theirs.stock, trade.give):
            return "they can no longer deliver"
    return None


@effect("answer_trade")
def _(ctx: TurnContext, agent: Agent, a: AnswerTrade) -> str:
    state = ctx.state
    trade = state.trades.pop(a.trade_id)
    ours, theirs = state.teams[trade.to_team], state.teams[trade.from_team]
    if not a.accept:
        ctx.emit(EventType.NEGOTIATION, f"{ours.name} turned down {theirs.name}'s trade"
                 + (f": {a.reason}" if a.reason else ""), agent.id, theirs.leader, team=ours.id, agreed=False)
        return "declined the trade"
    here, there = _store(state, ours.id), _store(state, theirs.id)
    assert here and there
    loss = 1 - ctx.rules.economy.trade_loss
    take(here.stock, trade.want)
    take(there.stock, trade.give)
    put(here.stock, {k: round(v * loss, 2) for k, v in trade.give.items()})
    put(there.stock, {k: round(v * loss, 2) for k, v in trade.want.items()})
    for leader in (ours.leader, theirs.leader):
        person = state.agents[leader]
        person.metrics.agreements += 1
        ctx.score(person, ctx.rules.scoring.agreement)
        credit(ctx, person, GoalKind.DIPLOMACY, 1)
    ctx.feel(ours.leader, "fair_trade", f"traded with {theirs.name}", theirs.leader, 0.6)
    ctx.feel(theirs.leader, "fair_trade", f"traded with {ours.name}", ours.leader, 0.6)
    ctx.emit(EventType.TRADE, f"{theirs.name} traded {fmt(trade.give)} for {ours.name}'s {fmt(trade.want)}",
             agent.id, theirs.leader, team=ours.id, give=trade.give, want=trade.want, partner=theirs.id)
    return "traded"


@check("propose_alliance")
def _(ctx: TurnContext, agent: Agent, a: ProposeAlliance) -> str | None:
    state = ctx.state
    org = _led_org(state, agent)
    if not ctx.rules.social.allow_alliances:
        return "alliances are not allowed in this game"
    if not org:
        return "only the head of an organization can propose"
    if a.to_team == org.id or a.to_team not in {t.id for t in state.organizations()}:
        return "no such organization"
    if a.to_team in state.allies(org.id):
        return "already allied"
    if any(p.from_team == org.id and p.to_team == a.to_team for p in state.proposals.values()):
        return "already proposed"
    return None


@effect("propose_alliance")
def _(ctx: TurnContext, agent: Agent, a: ProposeAlliance) -> str:
    state = ctx.state
    org = _led_org(state, agent)
    assert org
    proposal = AllianceProposal(id=state.next_id("p"), from_team=org.id, to_team=a.to_team,
                                expires=state.turn + ctx.rules.social.offer_expiry_turns)
    state.proposals[proposal.id] = proposal
    leader = state.teams[a.to_team].leader
    ctx.emit(EventType.NEGOTIATION, f"{org.name} proposed an alliance to {ctx.team_name(a.to_team)}"
             + (f": {a.pitch}" if a.pitch else ""), agent.id, leader, team=org.id, proposal=proposal.id)
    notify(ctx, agent.id, leader, "negotiation", a.pitch or "We would do better together.")
    return "proposed an alliance"


@check("answer_alliance")
def _(ctx: TurnContext, agent: Agent, a: AnswerAlliance) -> str | None:
    state = ctx.state
    proposal = state.proposals.get(a.proposal_id)
    org = _led_org(state, agent)
    if not proposal or not org or proposal.to_team != org.id:
        return "no such proposal"
    if a.accept:
        if not state.teams[proposal.from_team].active or state.org_of_team(proposal.from_team) != proposal.from_team:
            return "they no longer exist"
        size = 2 + len(state.allies(org.id)) + len(state.allies(proposal.from_team))
        if size > ctx.rules.social.max_alliance_orgs:
            return "the alliance would be too large"
    return None


@effect("answer_alliance")
def _(ctx: TurnContext, agent: Agent, a: AnswerAlliance) -> str:
    state = ctx.state
    proposal = state.proposals.pop(a.proposal_id)
    ours, theirs = state.teams[proposal.to_team], state.teams[proposal.from_team]
    if not a.accept:
        ctx.emit(EventType.ALLIANCE, f"{ours.name} declined an alliance with {theirs.name}"
                 + (f": {a.reason}" if a.reason else ""), agent.id, theirs.leader, team=ours.id, change="declined")
        ctx.feel(theirs.leader, "alliance_declined", f"{ours.name} declined our alliance", agent.id, -0.3)
        return "declined the alliance"
    alliance = Alliance(id=state.next_id("al"), teams=(theirs.id, ours.id), since=state.turn)
    state.alliances[alliance.id] = alliance
    for leader in (ours.leader, theirs.leader):
        person = state.agents[leader]
        person.metrics.agreements += 1
        ctx.score(person, ctx.rules.scoring.agreement)
        credit(ctx, person, GoalKind.DIPLOMACY, 1)
    ctx.feel(ours.leader, "allied", f"allied with {theirs.name}", theirs.leader, 1)
    ctx.feel(theirs.leader, "allied", f"allied with {ours.name}", ours.leader, 1)
    ctx.emit(EventType.ALLIANCE, f"{theirs.name} and {ours.name} formed an alliance", agent.id, theirs.leader,
             team=ours.id, change="formed", partner=theirs.id)
    return f"allied with {theirs.name}"


@check("break_alliance")
def _(ctx: TurnContext, agent: Agent, a: BreakAlliance) -> str | None:
    org = _led_org(ctx.state, agent)
    alliance = ctx.state.alliances.get(a.alliance_id)
    return None if org and alliance and org.id in alliance.teams else "no such alliance"


@effect("break_alliance")
def _(ctx: TurnContext, agent: Agent, a: BreakAlliance) -> str:
    state = ctx.state
    alliance = state.alliances.pop(a.alliance_id)
    ours = agent.team_id
    other = state.teams[alliance.teams[0] if alliance.teams[1] == ours else alliance.teams[1]]
    ctx.emit(EventType.ALLIANCE, f"{ctx.team_name(ours)} broke its alliance with {other.name}"
             + (f": {a.reason}" if a.reason else ""), agent.id, other.leader, team=ours, change="broken")
    ctx.feel(other.leader, "betrayed", f"{ctx.team_name(ours)} broke our alliance", agent.id, -1)
    return "broke the alliance"
