"""Team membership, leadership, dissolution and secession.

Teams nest through `parent_team`. An organization is simply a team tree, so
hierarchies, federations and splinter groups all come from the same few moves.
"""

from __future__ import annotations

from ..domain.enums import Capability, EventType
from ..domain.models import Agent, Goal, Objective, Team
from .context import TurnContext


def create_team(
    ctx: TurnContext, leader: Agent, name: str, title: str | None, goal: Goal | None, parent_team: str | None = None
) -> Team:
    state = ctx.state
    taken = {t.name for t in state.teams.values()}
    base, suffix = name, 2
    while name in taken:
        name = f"{base} {suffix}"
        suffix += 1
    team = Team(id=state.next_id("t"), name=name, leader=leader.id, parent_team=parent_team, created_turn=state.turn)
    if title and goal:
        team.objective = Objective(id=state.next_id("o"), title=title, goal=goal, origin="leader",
                                   created_turn=state.turn)
    state.teams[team.id] = team
    if leader.team_id:
        detach(ctx, leader, "to lead another team", quiet=True)
        if parent_team and not state.teams[parent_team].active:
            team.parent_team = None  # leaving emptied the parent team
    team.members.append(leader.id)
    leader.team_id = team.id
    parent = state.teams.get(team.parent_team or "")
    ctx.emit(EventType.TEAM, f"{leader.name} formed {name}" + (f" under {parent.name}" if parent else ""), leader.id,
             team=team.id, change="created", parent=team.parent_team)
    return team


def join(ctx: TurnContext, team: Team, agent: Agent, why: str = "") -> None:
    if agent.team_id == team.id:
        return
    if agent.team_id:
        detach(ctx, agent, f"to join {team.name}")
    team.members.append(agent.id)
    agent.team_id = team.id
    ctx.emit(EventType.TEAM, f"{agent.name} joined {team.name}" + (f": {why}" if why else ""), agent.id,
             team.leader, team=team.id, change="joined")


def detach(ctx: TurnContext, agent: Agent, why: str, quiet: bool = False) -> None:
    """Remove an agent from its team, handling leadership and empty teams."""
    state = ctx.state
    team = state.teams.get(agent.team_id or "")
    agent.team_id = None
    if not team or not team.active:
        return
    if agent.id in team.members:
        team.members.remove(agent.id)
    if not quiet:
        ctx.emit(EventType.TEAM, f"{agent.name} left {team.name} {why}".rstrip(), agent.id, team.leader, team=team.id,
                 change="left")
    if not team.members:
        dissolve(ctx, team, "nobody is left")
    elif team.leader == agent.id:
        succeed(ctx, team)


def standing(ctx: TurnContext, team: Team, candidate: Agent) -> float:
    """How strongly a team would back a candidate as its leader."""
    trust = [
        ctx.state.agents[m].memory.trust.get(candidate.id, 0) for m in team.members if m != candidate.id
    ]
    backing = sum(trust) / len(trust) if trust else 0
    return (
        candidate.skill(Capability.STRATEGY)
        + 0.6 * candidate.skill(Capability.DIPLOMACY)
        + 0.5 * candidate.personality.ambition
        + backing
    )


def succeed(ctx: TurnContext, team: Team) -> None:
    members = [ctx.state.agents[m] for m in team.members]
    heir = max(members, key=lambda a: (standing(ctx, team, a), a.id))
    team.leader = heir.id
    ctx.emit(EventType.TEAM, f"{heir.name} now leads {team.name}", heir.id, team=team.id, change="succession")
    ctx.feel(heir.id, "promoted", f"I now lead {team.name}", value=1)


def dissolve(ctx: TurnContext, team: Team, why: str) -> None:
    """End a team. Members fall back to the parent team while it has room."""
    state = ctx.state
    if not team.active:
        return
    team.dissolved_turn = state.turn
    team.dissolve_reason = why
    parent = state.teams.get(team.parent_team or "")
    if parent and not parent.active:
        parent = None
    subs = [t for t in state.teams.values() if t.active and t.parent_team == team.id]
    for sub in subs:
        sub.parent_team = parent.id if parent else None
    for member_id in list(team.members):
        member = state.agents[member_id]
        member.team_id = None
        if member.alive and parent and len(parent.members) < ctx.rules.spawning.max_team_size:
            parent.members.append(member.id)
            member.team_id = parent.id
    team.members = []
    heir = parent.id if parent else None
    if not parent and subs:
        heir = max(subs, key=lambda t: (len(t.members), t.id)).id
    for settlement in state.settlements.values():
        if settlement.team_id == team.id:
            settlement.team_id = heir
    for alliance_id, alliance in list(state.alliances.items()):
        if team.id in alliance.teams:
            del state.alliances[alliance_id]
    ctx.emit(EventType.TEAM, f"{team.name} dissolved: {why}", team.leader, team=team.id, change="dissolved")


def secede(ctx: TurnContext, team: Team, why: str) -> None:
    old = ctx.state.teams.get(team.parent_team or "")
    team.parent_team = None
    ctx.emit(EventType.TEAM, f"{team.name} broke away from {old.name if old else 'its organization'}: {why}",
             team.leader, old.leader if old else None, team=team.id, change="seceded")
    if old:
        ctx.feel(old.leader, "betrayed", f"{team.name} broke away", team.leader, -1)


def tidy(ctx: TurnContext) -> None:
    """Dissolve teams of one that never became teams."""
    state = ctx.state
    for team in list(state.teams.values()):
        if not team.active or len(team.members) > 1 or state.turn - team.created_turn < 10:
            continue
        has_subs = any(t.active and t.parent_team == team.id for t in state.teams.values())
        owns = any(s.team_id == team.id for s in state.settlements.values())
        if not has_subs and not owns:
            dissolve(ctx, team, "it never grew beyond one member")
