"""Primary actions: what an agent's body does."""

from __future__ import annotations

from ..domain.actions import (
    Attack,
    Build,
    FoundSettlement,
    Gather,
    Guard,
    Move,
    Raid,
    Rest,
    Retire,
    Spawn,
    WorkSite,
)
from ..domain.enums import AgentState, Capability, EventType, GoalKind, Resource, Tool
from ..domain.models import Agent, Settlement, distance
from . import geography, lifecycle, perception, teams
from .context import TurnContext, can_afford, floor1, fmt, put, take
from .registry import check, effect
from .work import credit

NEEDS_PICKAXE = {Resource.ORE, Resource.CRYSTAL}
REACH = 1


def tire(agent: Agent, amount: float) -> None:
    agent.energy = max(0, agent.energy - amount)


def strength(agent: Agent) -> float:
    return (3 + 10 * agent.skill(Capability.COMBAT)) * (2 if Tool.SPEAR in agent.tools else 1)


def _near(agent: Agent, pos: tuple[int, int]) -> str | None:
    return None if distance(agent.pos, pos) <= REACH else "too far away"


# --- movement and rest ------------------------------------------------------


@check("move")
def _(ctx: TurnContext, agent: Agent, a: Move) -> str | None:
    if not ctx.state.inside(a.target):
        return "that is off the map"
    if agent.energy < 1:
        return "no energy left"
    return None


@effect("move")
def _(ctx: TurnContext, agent: Agent, a: Move) -> str:
    start = agent.pos
    agent.pos, walked = geography.route(ctx.state, start, a.target, perception.speed(ctx.state, agent))
    tire(agent, 1.1 * walked)
    fresh = perception.sense(ctx, agent)
    if fresh:
        agent.metrics.explored += fresh
        ctx.score(agent, fresh * ctx.rules.scoring.explore)
        credit(ctx, agent, GoalKind.EXPLORE, fresh, pos=agent.pos)
    return f"moved to {agent.pos}" if walked else "could not get closer"


@check("rest")
def _(ctx: TurnContext, agent: Agent, a: Rest) -> str | None:
    return None


@effect("rest")
def _(ctx: TurnContext, agent: Agent, a: Rest) -> str:
    home = any(distance(s.pos, agent.pos) <= REACH for s in ctx.state.org_settlements(ctx.state.org_of(agent)))
    gain = ctx.rules.economy.rest_energy * (1.8 if home else 1)
    agent.energy = min(ctx.rules.economy.max_energy, agent.energy + gain)
    return "rested at home" if home else "rested"


# --- gathering ---------------------------------------------------------------


def _laden(ctx: TurnContext, agent: Agent) -> bool:
    return agent.carrying() >= perception.capacity(ctx.state, agent) - 0.5


@check("gather")
def _(ctx: TurnContext, agent: Agent, a: Gather) -> str | None:
    node = ctx.state.nodes.get(a.node_id)
    if not node:
        return "no such resource"
    if node.kind in NEEDS_PICKAXE and Tool.PICKAXE not in agent.tools:
        return f"mining {node.kind.value} takes a pickaxe"
    if _laden(ctx, agent) and not (node.kind == Resource.FOOD and agent.energy < 0.8 * ctx.rules.economy.max_energy):
        return "carrying as much as possible"
    if node.amount < 0.5:
        return "nothing left there"
    if agent.energy < 3:
        return "too tired"
    return _near(agent, node.pos)


@effect("gather")
def _(ctx: TurnContext, agent: Agent, a: Gather) -> str:
    node = ctx.state.nodes[a.node_id]
    economy = ctx.rules.economy
    amount = (economy.base_yield + economy.skill_yield * agent.skill(Capability.GATHERING)) * node.richness
    if node.kind == Resource.WOOD and Tool.AXE not in agent.tools:
        amount *= 0.55
    if node.kind == Resource.CRYSTAL:
        amount *= 0.6
    if any(e.kind == "storm" for e in ctx.state.effects):
        amount *= 0.6
    if _laden(ctx, agent):  # no room to carry food, so eat it on the spot
        amount = round(min(amount, node.amount, (economy.max_energy - agent.energy) / economy.food_energy), 2)
        node.amount = round(node.amount - amount, 3)
        agent.energy = min(economy.max_energy, agent.energy + amount * economy.food_energy)
        ctx.consumed += amount
        return f"foraged {amount:g} food"
    room = perception.capacity(ctx.state, agent) - agent.carrying()
    amount = round(min(amount, node.amount, room), 2)
    node.amount = round(node.amount - amount, 3)
    put(agent.inventory, {node.kind: amount})
    if node.id in agent.memory.nodes:
        agent.memory.nodes[node.id].amount = round(node.amount, 1)
    agent.metrics.gathered[node.kind] = round(agent.metrics.gathered.get(node.kind, 0) + amount, 2)
    tire(agent, 2.4)
    ctx.gathered += amount
    ctx.score(agent, amount * ctx.rules.scoring.gather)
    if node.amount < 0.5 and node.regen == 0:
        ctx.emit(EventType.RESOURCE, f"The {node.kind.value} at {node.pos} is exhausted", agent.id, node=node.id)
    return f"gathered {amount:g} {node.kind.value}"


# --- settlements ---------------------------------------------------------------


def _abandoned(ctx: TurnContext, agent: Agent) -> Settlement | None:
    return next((s for s in ctx.state.settlements.values()
                 if s.team_id is None and distance(s.pos, agent.pos) <= REACH), None)


@check("found")
def _(ctx: TurnContext, agent: Agent, a: FoundSettlement) -> str | None:
    if ctx.state.org_settlements(ctx.state.org_of(agent)):
        return "the organization already has a settlement"
    if _abandoned(ctx, agent):
        return None
    if any(distance(s.pos, agent.pos) < 4 for s in ctx.state.settlements.values()):
        return "too close to another settlement"
    if not can_afford(agent.inventory, {Resource.WOOD: ctx.rules.economy.settlement_wood}):
        return f"needs {ctx.rules.economy.settlement_wood:g} wood"
    return None


@effect("found")
def _(ctx: TurnContext, agent: Agent, a: FoundSettlement) -> str:
    state = ctx.state
    if state.org_of(agent) is None:
        teams.create_team(ctx, agent, f"{a.name} Company", None, None)
    org_id = state.org_of(agent)
    ruin = _abandoned(ctx, agent)
    if ruin:
        ruin.team_id = org_id
        ctx.emit(EventType.TEAM, f"{agent.name} claimed the abandoned settlement {ruin.name}", agent.id, team=org_id,
                 change="claimed", settlement=ruin.id)
        return f"claimed {ruin.name}"
    take(agent.inventory, {Resource.WOOD: ctx.rules.economy.settlement_wood})
    settlement = Settlement(id=state.next_id("s"), name=a.name, pos=agent.pos, team_id=org_id, founder=agent.id,
                            founded_turn=state.turn)
    state.settlements[settlement.id] = settlement
    tire(agent, 6)
    ctx.score(agent, 12)
    credit(ctx, agent, GoalKind.BUILD, 6, target=settlement.id)
    ctx.emit(EventType.TEAM, f"{agent.name} founded {a.name} for {ctx.team_name(org_id)}", agent.id, team=org_id,
             change="settlement", settlement=settlement.id)
    return f"founded {a.name}"


@check("build")
def _(ctx: TurnContext, agent: Agent, a: Build) -> str | None:
    settlement = ctx.state.settlements.get(a.settlement_id)
    if not settlement:
        return "no such settlement"
    if settlement.team_id != ctx.state.org_of(agent) and settlement.team_id not in ctx.state.allies(ctx.state.org_of(agent)):
        return "that settlement belongs to others"
    if Tool.TOOLKIT not in agent.tools:
        return "construction takes a toolkit"
    if settlement.level + 1 not in perception.LEVEL_COST:
        return "nothing left to build"
    if settlement.work == 0 and not can_afford(settlement.stock, perception.LEVEL_COST[settlement.level + 1][0]):
        return f"the stores lack {fmt(perception.LEVEL_COST[settlement.level + 1][0])}"
    if agent.energy < 4:
        return "too tired"
    return _near(agent, settlement.pos)


@effect("build")
def _(ctx: TurnContext, agent: Agent, a: Build) -> str:
    settlement = ctx.state.settlements[a.settlement_id]
    cost, work = perception.LEVEL_COST[settlement.level + 1]
    if settlement.work == 0:
        take(settlement.stock, cost)
        ctx.emit(EventType.RESOURCE, f"{agent.name} broke ground on level {settlement.level + 1} of {settlement.name}",
                 agent.id, team=settlement.team_id, spent=cost)
    done = round(1 + 4 * agent.skill(Capability.BUILDING), 2)
    settlement.work = round(settlement.work + done, 2)
    agent.metrics.built = round(agent.metrics.built + done, 2)
    tire(agent, 3)
    ctx.score(agent, done * ctx.rules.scoring.build)
    credit(ctx, agent, GoalKind.BUILD, done, target=settlement.id)
    if settlement.work >= work:
        settlement.level += 1
        settlement.work = 0
        ctx.emit(EventType.TEAM, f"{settlement.name} reached level {settlement.level}", agent.id,
                 team=settlement.team_id, change="level", settlement=settlement.id, level=settlement.level)
        return f"completed level {settlement.level} of {settlement.name}"
    return f"built at {settlement.name} ({settlement.work:g}/{work:g})"


# --- creation ---------------------------------------------------------------------


@check("spawn")
def _(ctx: TurnContext, agent: Agent, a: Spawn) -> str | None:
    problem = lifecycle.check_spawn(ctx, agent, a)
    if problem:
        ctx.emit(EventType.SPAWN_REFUSED, f"{agent.name} may not create {'an agent' if len(a.blueprints) == 1 else f'{len(a.blueprints)} agents'}: {problem}",
                 agent.id, reason=problem)
    return problem


@effect("spawn")
def _(ctx: TurnContext, agent: Agent, a: Spawn) -> str:
    ctx.emit(EventType.SPAWN_DECISION, f"{agent.name} decided to create {', '.join(b.role for b in a.blueprints)}. "
             f"{a.rationale}".strip(), agent.id, team=agent.team_id, roles=[b.role for b in a.blueprints],
             rationale=a.rationale, placement=a.placement)
    result = lifecycle.spawn(ctx, agent, a)
    if not result.ok:
        ctx.emit(EventType.SPAWN_REFUSED, f"{agent.name}: {result.reason}", agent.id, reason=result.reason)
        return result.reason
    agent.memory.lessons.spawns += len(result.created)
    return f"created {', '.join(c.name for c in result.created)} for {fmt(result.cost)}"


# --- conflict -----------------------------------------------------------------------


@check("attack")
def _(ctx: TurnContext, agent: Agent, a: Attack) -> str | None:
    threat = ctx.state.threats.get(a.threat_id)
    if not threat:
        return "it is gone"
    if agent.energy < 5:
        return "too tired"
    return _near(agent, threat.pos)


@effect("attack")
def _(ctx: TurnContext, agent: Agent, a: Attack) -> str:
    threat = ctx.state.threats[a.threat_id]
    dealt = round(min(threat.hp, strength(agent) * ctx.rng(f"hit/{agent.id}").uniform(0.7, 1.3)), 1)
    threat.hp = round(threat.hp - dealt, 1)
    agent.metrics.fought = round(agent.metrics.fought + dealt, 1)
    tire(agent, 5)
    ctx.score(agent, dealt * ctx.rules.scoring.combat)
    credit(ctx, agent, GoalKind.DEFEND, dealt, target=threat.id)
    if threat.hp <= 0:
        del ctx.state.threats[threat.id]
        loot = {Resource.FOOD: round(threat.strength / 2)}
        put(agent.inventory, loot)
        ctx.emit(EventType.THREAT, f"{agent.name} drove off the {threat.name}", agent.id, team=agent.team_id,
                 threat=threat.id, change="defeated")
        for other in ctx.state.living():
            if other.id != agent.id and distance(other.pos, threat.pos) <= 3:
                ctx.feel(other.id, "protected", f"{agent.name} drove off the {threat.name}", agent.id, 1)
        return f"defeated the {threat.name}"
    return f"struck the {threat.name} for {dealt:g}"


@check("guard")
def _(ctx: TurnContext, agent: Agent, a: Guard) -> str | None:
    settlement = ctx.state.settlements.get(a.settlement_id)
    if not settlement:
        return "no such settlement"
    return _near(agent, settlement.pos)


@effect("guard")
def _(ctx: TurnContext, agent: Agent, a: Guard) -> str:
    ctx.guards[a.settlement_id].append(agent.id)
    tire(agent, 0.8)
    credit(ctx, agent, GoalKind.DEFEND, 1 + 2 * agent.skill(Capability.COMBAT), target=a.settlement_id)
    return f"stood guard at {ctx.state.settlements[a.settlement_id].name}"


@check("raid")
def _(ctx: TurnContext, agent: Agent, a: Raid) -> str | None:
    if not ctx.rules.social.allow_raids:
        return "raids are not allowed in this game"
    settlement = ctx.state.settlements.get(a.settlement_id)
    if not settlement:
        return "no such settlement"
    org = ctx.state.org_of(agent)
    if settlement.team_id == org:
        return "that is our own settlement"
    if settlement.team_id in ctx.state.allies(org):
        return "we are allied"
    if max(settlement.stock.values(), default=0) < 1:
        return "nothing to take"
    if agent.energy < 10:
        return "too tired"
    return _near(agent, settlement.pos)


@effect("raid")
def _(ctx: TurnContext, agent: Agent, a: Raid) -> str:
    state = ctx.state
    settlement = state.settlements[a.settlement_id]
    defenders = [state.agents[g] for g in ctx.guards[settlement.id]]
    defence = 7 * settlement.level + sum(strength(d) for d in defenders)
    roll = strength(agent) * ctx.rng(f"raid/{agent.id}").uniform(0.6, 1.6)
    tire(agent, 9)
    victims = [m.id for m in state.org_members(settlement.team_id)] if settlement.team_id else []
    if roll <= defence:
        tire(agent, 12)
        ctx.emit(EventType.RAID, f"{agent.name}'s raid on {settlement.name} was beaten back", agent.id,
                 settlement.founder, team=agent.team_id, success=False, settlement=settlement.id)
        for victim in victims:
            ctx.feel(victim, "raid_attempt", f"{agent.name} tried to raid us", agent.id, -0.6)
        return "the raid failed"
    room = max(0, perception.capacity(state, agent) - agent.carrying())
    kind = max(settlement.stock, key=lambda k: (settlement.stock[k], k))
    loot = {kind: floor1(min(room, settlement.stock[kind], 4 + roll / 3))}
    take(settlement.stock, loot)
    put(agent.inventory, loot)
    ctx.emit(EventType.RAID, f"{agent.name} raided {settlement.name} and took {fmt(loot)}", agent.id,
             settlement.founder, team=agent.team_id, success=True, settlement=settlement.id, loot=loot)
    for victim in victims:
        ctx.feel(victim, "raided", f"{agent.name} stole from us", agent.id, -1)
    ctx.feel(agent.id, "raid_done", f"I raided {settlement.name}", value=1)
    return f"took {fmt(loot)}"


# --- sites ----------------------------------------------------------------------------


@check("work_site")
def _(ctx: TurnContext, agent: Agent, a: WorkSite) -> str | None:
    site = ctx.state.sites.get(a.site_id)
    if not site or site.done_turn is not None:
        return "nothing left to do there"
    if agent.energy < 4:
        return "too tired"
    return _near(agent, site.pos)


@effect("work_site")
def _(ctx: TurnContext, agent: Agent, a: WorkSite) -> str:
    site = ctx.state.sites[a.site_id]
    done = 0.8 + 2.6 * agent.skill(site.capability)
    tire(agent, 3)
    site.contributions[agent.id] = round(site.contributions.get(agent.id, 0) + done, 2)
    site.progress = round(site.progress + done, 2)
    agent.metrics.site_work = round(agent.metrics.site_work + done, 2)
    ctx.score(agent, done * ctx.rules.scoring.site)
    credit(ctx, agent, GoalKind.SITE, done, target=site.id)
    if site.progress < site.effort:
        return f"worked on the {site.name}"
    if len(site.contributions) < site.crew:
        site.progress = round(site.effort - 0.1, 2)
        return f"the {site.name} will not open without {site.crew} different minds"
    site.done_turn = ctx.state.turn
    pool = sum(site.contributions.values())
    helpers = [i for i in site.contributions if ctx.state.agents[i].alive]
    orgs = {ctx.state.org_of(ctx.state.agents[i]) for i in helpers}
    for helper_id in helpers:
        share = {k: round(v * site.contributions[helper_id] / pool, 1) for k, v in site.reward.items()}
        put(ctx.state.agents[helper_id].inventory, share)
        ctx.score(ctx.state.agents[helper_id], 8)
        for other in helpers:
            if other != helper_id:
                ctx.feel(helper_id, "worked_together", f"we opened the {site.name} together", other, 0.6)
    ctx.emit(EventType.SITE, f"The {site.name} was opened by {', '.join(ctx.name(i) for i in helpers)}: "
             f"{fmt(site.reward)}", agent.id, team=agent.team_id, site=site.id, helpers=helpers,
             cross_team=len(orgs) > 1)
    return f"opened the {site.name}"


# --- leaving --------------------------------------------------------------------------


@check("retire")
def _(ctx: TurnContext, agent: Agent, a: Retire) -> str | None:
    if len(ctx.state.living()) <= 1:
        return "someone has to stay"
    return None


@effect("retire")
def _(ctx: TurnContext, agent: Agent, a: Retire) -> str:
    lifecycle.end(ctx, agent, AgentState.COMPLETED, a.reason or "its purpose was served")
    return "retired"
