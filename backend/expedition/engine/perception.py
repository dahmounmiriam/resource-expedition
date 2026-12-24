"""Turning the true state into what one agent can perceive.

Fog of war is real here: agents act on beliefs that may be stale, and learn about
distant places only by going there or being told.
"""

from __future__ import annotations

from ..domain.enums import OPEN_TASK_STATES, Capability, EventType, Resource, TaskStatus, Tool
from ..domain.models import Agent, GameState, NodeBelief, PlaceBelief, Settlement, Stock, distance
from ..domain.observation import (
    AgentView,
    InviteView,
    NodeView,
    Observation,
    OrgView,
    SettlementView,
    SiteView,
    Subordinate,
    TeamView,
    ThreatView,
)
from ..domain.rules import StageRule
from . import geography
from .context import TurnContext, put
from .lifecycle import limits_for

LEVEL_COST: dict[int, tuple[Stock, float]] = {
    2: ({Resource.WOOD: 26, Resource.ORE: 8}, 20),
    3: ({Resource.WOOD: 36, Resource.ORE: 26}, 32),
    4: ({Resource.WOOD: 30, Resource.ORE: 40, Resource.CRYSTAL: 12}, 46),
    5: ({Resource.WOOD: 50, Resource.ORE: 60, Resource.CRYSTAL: 20}, 60),
    6: ({Resource.WOOD: 60, Resource.ORE: 80, Resource.CRYSTAL: 30}, 80),
}


def vision(state: GameState, agent: Agent) -> int:
    radius = state.rules.world.base_vision + round(2 * agent.skill(Capability.SCOUTING))
    if Tool.COMPASS in agent.tools:
        radius += 1
    if any(e.kind == "storm" for e in state.effects):
        radius -= 1
    return max(1, radius)


def speed(state: GameState, agent: Agent) -> int:
    steps = 3 if Tool.COMPASS in agent.tools else 2
    if any(e.kind == "storm" for e in state.effects):
        steps -= 1
    return max(1, steps)


def capacity(state: GameState, agent: Agent) -> float:
    return state.rules.economy.carry_capacity * (1.75 if Tool.SATCHEL in agent.tools else 1)


def sense(ctx: TurnContext, agent: Agent) -> int:
    """Update an agent's memory with what it can see. Returns newly surveyed tiles."""
    state = ctx.state
    width, height = state.rules.world.width, state.rules.world.height
    radius = vision(state, agent)
    seen = geography.disc(agent.pos, radius, width, height)
    known = int(agent.memory.known_map, 16)
    fresh = (seen & ~known).bit_count()
    if fresh:
        agent.memory.known_map = format(known | seen, "x")
    for node in state.nodes.values():
        if distance(node.pos, agent.pos) <= radius:
            agent.memory.nodes[node.id] = NodeBelief(
                id=node.id, kind=node.kind, pos=node.pos, amount=round(node.amount, 1), seen_turn=state.turn
            )
            if node.found_by is None:
                node.found_by = agent.id
                ctx.emit(EventType.DISCOVERY, f"{agent.name} discovered {node.kind.value} at {node.pos}", agent.id,
                         node=node.id, kind=node.kind)
    for site in state.sites.values():
        if site.done_turn is not None:
            agent.memory.sites.pop(site.id, None)
        elif distance(site.pos, agent.pos) <= radius:
            agent.memory.sites[site.id] = PlaceBelief(id=site.id, pos=site.pos, seen_turn=state.turn)
            if site.found_by is None:
                site.found_by = agent.id
                ctx.emit(EventType.DISCOVERY, f"{agent.name} found an ancient site, the {site.name}", agent.id,
                         site=site.id)
    for settlement in state.settlements.values():
        if distance(settlement.pos, agent.pos) <= max(radius, 5):  # smoke carries further than sight
            agent.memory.settlements[settlement.id] = PlaceBelief(
                id=settlement.id, pos=settlement.pos, seen_turn=state.turn
            )
    return fresh


def coalition_stock(state: GameState, org_id: str | None) -> tuple[Stock, int]:
    stock: Stock = {}
    level = 0
    for org in {org_id} | state.allies(org_id) if org_id else set():
        for settlement in state.org_settlements(org):
            put(stock, settlement.stock)
            level = max(level, settlement.level)
    return stock, level


def readiness(stage: StageRule, stock: Stock, level: int) -> float:
    parts = [min(1.0, level / stage.level)] if stage.level else []
    parts += [min(1.0, stock.get(kind, 0) / need) for kind, need in stage.stock.items() if need > 0]
    return round(sum(parts) / len(parts), 3) if parts else 1.0


class Perception:
    """Builds observations for one turn, reusing the shared public facts."""

    def __init__(self, state: GameState) -> None:
        self.state = state
        self.alive = state.living()
        self.org = {a.id: state.org_of(a) for a in self.alive}
        self.stage = state.current_stage()
        self.open_tasks = [t for t in state.tasks.values() if t.status in OPEN_TASK_STATES]
        self.load: dict[str, int] = {}
        for task in self.open_tasks:
            if task.status == TaskStatus.ACTIVE:
                self.load[task.assignee] = self.load.get(task.assignee, 0) + 1
        self.org_sizes: dict[str, int] = {}
        for org_id in self.org.values():
            if org_id:
                self.org_sizes[org_id] = self.org_sizes.get(org_id, 0) + 1
        self.org_ready: dict[str, tuple[float, int]] = {}
        for org in state.organizations():
            stock, level = coalition_stock(state, org.id)
            self.org_ready[org.id] = (readiness(self.stage, stock, level), level)

    # --- pieces ---------------------------------------------------------------

    def _view(self, me: Agent, other: Agent, visible: bool) -> dict:
        close = other.team_id is not None and other.team_id == me.team_id or other.parent_id == me.id
        return {
            "id": other.id,
            "name": other.name,
            "role": other.role,
            "generation": other.generation,
            "team_id": other.team_id,
            "org_id": self.org.get(other.id),
            "skills": dict(other.skills),
            "tools": list(other.tools),
            "pos": other.pos if visible or close else None,
            "energy": round(other.energy, 1) if close else None,
            "open_tasks": self.load.get(other.id, 0),
            "trust": round(me.memory.trust.get(other.id, 0), 3),
        }

    def _settlement(self, me: Agent, settlement: Settlement, org_id: str | None, allies: set[str]) -> SettlementView:
        mine = org_id is not None and settlement.team_id == org_id
        allied = settlement.team_id in allies
        cost, work = LEVEL_COST.get(settlement.level + 1, (None, 0))
        return SettlementView(
            id=settlement.id,
            name=settlement.name,
            pos=settlement.pos,
            org_id=settlement.team_id,
            mine=mine,
            allied=allied,
            level=settlement.level,
            distance=distance(settlement.pos, me.pos),
            stock=dict(settlement.stock) if mine or allied else None,
            next_cost=dict(cost) if cost and mine else None,
            work_left=max(0, work - settlement.work) if mine else 0,
            under_way=mine and settlement.work > 0,
        )

    def observe(self, me: Agent, spawned_this_turn: int = 0) -> Observation:
        state = self.state
        width, height = state.rules.world.width, state.rules.world.height
        radius = vision(state, me)
        org_id = self.org.get(me.id)
        allies = state.allies(org_id)
        team = state.teams.get(me.team_id or "")
        leads_team = bool(team and team.leader == me.id)

        agents: list[AgentView] = []
        subordinates: list[Subordinate] = []
        sub_leaders = {t.leader for t in state.teams.values() if t.active and team and t.parent_team == team.id}
        for other in self.alive:
            if other.id == me.id:
                continue
            visible = distance(other.pos, me.pos) <= radius
            is_child = other.parent_id == me.id
            is_member = leads_team and (other.team_id == me.team_id or other.id in sub_leaders)
            same_org = org_id is not None and self.org.get(other.id) == org_id
            if is_child or is_member:
                window = other.metrics.recent_scores
                subordinates.append(
                    Subordinate(
                        **self._view(me, other, visible),
                        is_child=is_child,
                        is_member=is_member,
                        age=state.turn - other.created_turn,
                        score=other.metrics.score,
                        rate=round(sum(window) / len(window), 2) if window else 0,
                        tasks_completed=other.metrics.tasks_completed,
                        tasks_failed=other.metrics.tasks_failed,
                        tasks_rejected=other.metrics.tasks_rejected,
                        idle_turns=other.metrics.idle_turns,
                    )
                )
            if visible or same_org or is_child or other.id == me.parent_id:
                agents.append(AgentView(**self._view(me, other, visible)))

        nodes = []
        for belief in me.memory.nodes.values():
            gap = distance(belief.pos, me.pos)
            visible = gap <= radius
            workers = sum(1 for a in self.alive if a.id != me.id and distance(a.pos, belief.pos) <= 1) if visible else 0
            nodes.append(NodeView(id=belief.id, kind=belief.kind, pos=belief.pos, amount=belief.amount, distance=gap,
                                  visible=visible, seen_turn=belief.seen_turn, workers=workers))
        nodes.sort(key=lambda n: (n.distance, n.id))

        sites = []
        for place in me.memory.sites.values():
            site = state.sites[place.id]
            if site.done_turn is None:
                sites.append(SiteView(
                    id=site.id, name=site.name, pos=site.pos, capability=site.capability,
                    remaining=max(0.1, round(site.effort - site.progress, 1)), crew=site.crew,
                    distance=distance(site.pos, me.pos),
                    present=sum(1 for a in self.alive if a.id != me.id and distance(a.pos, site.pos) <= 1),
                ))

        known = [
            s for s in state.settlements.values()
            if s.team_id == org_id and org_id or s.team_id in allies or s.id in me.memory.settlements
        ]
        settlements = sorted(
            (self._settlement(me, s, org_id, allies) for s in known), key=lambda s: (s.distance, s.id)
        )

        mask = int(me.memory.known_map, 16)
        edge = geography.frontier(mask, width, height)
        edge.sort(key=lambda p: (distance(p, me.pos), p))
        # Nearby choices plus a spread of far ones, so agents can split up.
        picks = edge[:8] + edge[8 :: max(1, (len(edge) - 8) // 10 or 1)]

        org_stock: Stock = {}
        org_level = 0
        for settlement in state.org_settlements(org_id):
            put(org_stock, settlement.stock)
            org_level = max(org_level, settlement.level)
        shared, _ = coalition_stock(state, org_id)

        return Observation(
            turn=state.turn,
            turns_left=max(0, state.rules.max_turns - state.turn),
            seed=state.seed,
            me=me.model_copy(deep=True),
            org_id=org_id,
            leads_team=leads_team,
            leads_org=leads_team and me.team_id == org_id,
            economy=state.rules.economy,
            spawning=state.rules.spawning,
            social=state.rules.social,
            termination=state.rules.termination,
            limits=limits_for(state, me, spawned_this_turn),
            speed=speed(state, me),
            capacity=capacity(state, me),
            stage_index=state.stage,
            stage=self.stage.model_copy(deep=True),
            org_stock=org_stock,
            org_level=org_level,
            org_size=self.org_sizes.get(org_id or "", 1),
            coalition_stock=shared,
            coalition=1 + len(allies),
            agents=agents,
            subordinates=subordinates,
            team=self._team(team),
            orgs=self._orgs(me, org_id, allies),
            nodes=nodes,
            sites=sites,
            threats=[
                ThreatView(id=t.id, name=t.name, pos=t.pos, hp=round(t.hp, 1), strength=t.strength,
                           distance=distance(t.pos, me.pos))
                for t in state.threats.values()
                if distance(t.pos, me.pos) <= radius + 1
                or any(distance(t.pos, s.pos) <= 5 for s in state.org_settlements(org_id))
            ],
            settlements=settlements,
            frontier=picks[:18],
            explored_fraction=round(mask.bit_count() / (width * height), 3),
            conditions=[e.kind for e in state.effects],
            inbox=[m.model_copy(deep=True) for m in me.inbox],
            my_tasks=[t.model_copy(deep=True) for t in self.open_tasks if t.assignee == me.id],
            issued_tasks=[t.model_copy(deep=True) for t in self.open_tasks if t.issuer == me.id],
            invites=[
                InviteView(
                    id=i.id, team_id=i.team_id, team_name=state.teams[i.team_id].name, inviter=i.inviter,
                    leader=state.teams[i.team_id].leader,
                    size=len(state.teams[i.team_id].members),
                    has_settlement=bool(state.org_settlements(state.org_of_team(i.team_id))),
                    trust=round(me.memory.trust.get(state.teams[i.team_id].leader, 0), 3),
                )
                for i in state.invites.values()
                if i.agent_id == me.id and state.teams[i.team_id].active
            ],
            trades=[t.model_copy(deep=True) for t in state.trades.values()
                    if leads_team and t.to_team == org_id and me.team_id == org_id],
            alliance_proposals=[p.model_copy() for p in state.proposals.values()
                                if leads_team and p.to_team == org_id and me.team_id == org_id],
            alliance_ids={
                (a.teams[0] if a.teams[1] == org_id else a.teams[1]): a.id
                for a in state.alliances.values() if org_id in a.teams
            },
        )

    def _team(self, team) -> TeamView | None:
        if not team:
            return None
        window = team.recent_scores
        return TeamView(
            id=team.id,
            name=team.name,
            leader=team.leader,
            members=list(team.members),
            parent_team=team.parent_team,
            sub_teams=[t.id for t in self.state.teams.values() if t.active and t.parent_team == team.id],
            objective_title=team.objective.title if team.objective else None,
            objective=team.objective.goal.model_copy() if team.objective and team.objective.status == "open" else None,
            objective_progress=team.objective.progress if team.objective else 0,
            rate=round(sum(window) / len(window), 2) if window else 0,
            age=self.state.turn - team.created_turn,
        )

    def _orgs(self, me: Agent, org_id: str | None, allies: set[str]) -> list[OrgView]:
        views = []
        for org in self.state.organizations():
            if org.id == org_id:
                continue
            leader = self.state.agents[org.leader]
            ready, level = self.org_ready[org.id]
            views.append(OrgView(
                id=org.id, name=org.name, leader=leader.id, leader_name=leader.name,
                size=self.org_sizes.get(org.id, 0), level=level, allied=org.id in allies,
                coalition=1 + len(self.state.allies(org.id)),
                trust=round(me.memory.trust.get(leader.id, 0), 3), readiness=ready,
            ))
        return views
