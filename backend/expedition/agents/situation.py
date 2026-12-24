"""How an agent sizes up what it perceives. Pure functions of an Observation."""

from __future__ import annotations

import random
from functools import cached_property

from ..domain.enums import Capability, GoalKind, Resource, TaskStatus, Tool
from ..domain.models import Goal, Objective, Pos, Stock, Task, distance
from ..domain.observation import NodeView, Observation, SettlementView

C, R, T, G = Capability, Resource, Tool, GoalKind

CAPABILITY_OF: dict[GoalKind, Capability] = {
    G.EXPLORE: C.SCOUTING,
    G.GATHER: C.GATHERING,
    G.BUILD: C.BUILDING,
    G.DEFEND: C.COMBAT,
    G.SITE: C.STRATEGY,
    G.LEAD: C.STRATEGY,
    G.DIPLOMACY: C.DIPLOMACY,
}

# Rough progress one capable agent makes per turn, travel included. Agents use
# these to estimate workloads; the engine never does.
PACE: dict[GoalKind, float] = {
    G.EXPLORE: 5.0,
    G.GATHER: 1.6,
    G.BUILD: 3.2,
    G.DEFEND: 4.0,
    G.SITE: 2.2,
    G.LEAD: 0.3,
    G.DIPLOMACY: 0.15,
}

TOOL_FOR: dict[Resource, Tool] = {R.ORE: T.PICKAXE, R.CRYSTAL: T.PICKAXE, R.WOOD: T.AXE}


def tool_needed(goal: Goal) -> Tool | None:
    """The tool without which a goal is out of reach (or painfully slow)."""
    if goal.kind == G.GATHER and goal.resource:
        return TOOL_FOR.get(goal.resource)
    if goal.kind == G.BUILD:
        return T.TOOLKIT
    if goal.kind == G.DEFEND:
        return T.SPEAR
    return None


class Situation:
    def __init__(self, obs: Observation) -> None:
        self.obs = obs
        self.me = obs.me
        self.traits = obs.me.personality
        self.rng = random.Random(f"{obs.seed}/{obs.turn}/{obs.me.id}/mind")

    # --- basics ---------------------------------------------------------------

    @cached_property
    def home(self) -> SettlementView | None:
        return next((s for s in self.obs.settlements if s.mine), None)

    @cached_property
    def at_home(self) -> bool:
        return self.home is not None and self.home.distance <= 1

    @cached_property
    def vigor(self) -> float:
        return self.me.energy / self.obs.economy.max_energy

    @cached_property
    def load(self) -> float:
        return self.me.carrying() / self.obs.capacity

    @cached_property
    def full(self) -> bool:
        return self.obs.capacity - self.me.carrying() < 0.5

    @cached_property
    def food_reserve(self) -> float:
        """Food an agent keeps for itself rather than handing in."""
        return 2 + 3 * self.traits.caution

    def held(self, kind: Resource) -> float:
        return self.me.inventory.get(kind, 0)

    # --- what the organization is missing ----------------------------------------

    @cached_property
    def targets(self) -> Stock:
        """Stock the group should hold: the current stage, the next building level, and a food buffer."""
        obs = self.obs
        want: Stock = dict(obs.stage.stock)
        if self.home and self.home.next_cost and obs.org_level < obs.stage.level and not self.home.under_way:
            for kind, amount in self.home.next_cost.items():
                want[kind] = want.get(kind, 0) + amount if kind not in obs.stage.stock else max(want[kind], amount)
        if self.home is None:
            want[R.WOOD] = max(want.get(R.WOOD, 0), obs.economy.settlement_wood)
        want[R.FOOD] = want.get(R.FOOD, 0) + 2.5 * obs.org_size
        return want

    @cached_property
    def deficits(self) -> Stock:
        have = self.obs.coalition_stock
        gaps = {k: max(0.0, v - have.get(k, 0)) for k, v in self.targets.items()}
        # Allied stores count towards the goal, but only our own can be built with.
        for kind, short in self.shortfall.items():
            gaps[kind] = max(gaps.get(kind, 0), short)
        return gaps

    @cached_property
    def shortfall(self) -> Stock:
        """Materials missing from our own stores before the next level can start."""
        home = self.home
        if not home or not home.next_cost or home.under_way or self.obs.org_level >= self.obs.stage.level:
            return {}
        stock = home.stock or {}
        return {k: v - stock.get(k, 0) for k, v in home.next_cost.items() if stock.get(k, 0) < v}

    @cached_property
    def ready_to_build(self) -> bool:
        """Construction is under way, or the materials are mostly there."""
        home = self.home
        if not home or not home.next_cost:
            return False
        return home.under_way or sum(self.shortfall.values()) <= 0.35 * sum(home.next_cost.values())

    @cached_property
    def urgency(self) -> Stock:
        return {k: min(1.0, d / max(1.0, self.targets.get(k, 0), d)) for k, d in self.deficits.items()}

    @cached_property
    def food_per_head(self) -> float:
        return self.obs.org_stock.get(R.FOOD, 0) / max(1, self.obs.org_size)

    # --- duties ----------------------------------------------------------------------

    @cached_property
    def duties(self) -> list[Task]:
        return [t for t in self.obs.my_tasks if t.status == TaskStatus.ACTIVE]

    @cached_property
    def aims(self) -> list[Objective]:
        return [o for o in self.me.objectives if o.status == "open"]

    # --- places ------------------------------------------------------------------------

    def can_gather(self, kind: Resource) -> bool:
        return kind not in (R.ORE, R.CRYSTAL) or T.PICKAXE in self.me.tools

    def best_node(self, kind: Resource) -> NodeView | None:
        """Weigh distance against what should be left there, discounting old news and crowds."""
        slots = self.obs.economy.node_slots

        def worth(node: NodeView) -> float:
            stale = min(20, self.obs.turn - node.seen_turn) * (0.02 if node.kind in (R.ORE, R.CRYSTAL) else 0.01)
            crowd = 0.55 * max(0, node.workers - slots + 1)
            haul = min(node.amount, self.obs.capacity) / self.obs.capacity
            return haul - 0.055 * node.distance - stale - crowd

        nodes = [n for n in self.obs.nodes if n.kind == kind and n.amount >= 2]
        return max(nodes, key=lambda n: (worth(n), n.id), default=None)

    def edge_of_map(self, region: Pos | None = None) -> Pos | None:
        """Pick unexplored ground, spreading out from team-mates."""
        if not self.obs.frontier:
            return None
        mates = [a.pos for a in self.obs.agents if a.pos and a.pos != self.me.pos]

        def appeal(pos: Pos) -> float:
            gap = distance(pos, self.me.pos)
            near_mate = sum(1 for m in mates if distance(m, pos) < distance(self.me.pos, pos) + 1)
            toward = -0.8 * distance(pos, region) if region else 0
            # A stable personal bearing keeps an agent from dithering between equal choices.
            bearing = random.Random(f"{self.me.id}/{pos[0] // 6}/{pos[1] // 6}").random() * 3
            return -gap - 1.5 * near_mate + toward + bearing

        return max(self.obs.frontier, key=lambda p: (appeal(p), p))

    def fight(self) -> float:
        """Own fighting ability from 0 to about 1."""
        base = (3 + 10 * self.me.skill(C.COMBAT)) * (2 if T.SPEAR in self.me.tools else 1)
        return min(1.0, base / 22)
