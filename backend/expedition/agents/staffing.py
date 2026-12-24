"""Should I create other agents? How many, and what should they be?

This is the reasoning behind recursion. Any agent of any generation runs it on
its own responsibilities, so a hierarchy grows only where workloads justify it:

1. Demand   - agent-turns needed by my tasks, my objectives and, if I lead, my group.
2. Capacity - agent-turns the people already on that work can supply.
3. Gap      - what is missing, including tools nobody around me has.
4. Worth    - the gap a new agent would close against what it costs to make and feed.
5. Design   - role, skills, tools, personality and a first task for each position.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ..domain.actions import AgentBlueprint, Spawn, StaffingAssessment, TaskSpec, Withdraw
from ..domain.enums import Capability, GoalKind, Resource, Tool
from ..domain.models import Goal, Personality, Stock, total
from .situation import CAPABILITY_OF, PACE, Situation, tool_needed

C, R, T, G = Capability, Resource, Tool, GoalKind

ROLES: dict[str, list[str]] = {
    "food": ["Forager", "Provisioner", "Harvester"],
    "wood": ["Feller", "Timber Hauler", "Forester"],
    "ore": ["Ore Miner", "Seam Cutter", "Digger"],
    "crystal": ["Crystal Seeker", "Gem Cutter", "Deep Miner"],
    C.SCOUTING: ["Explorer", "Surveyor", "Ranger"],
    C.BUILDING: ["Builder", "Mason", "Engineer"],
    C.COMBAT: ["Defender", "Sentinel", "Warden"],
    C.STRATEGY: ["Strategist", "Planner", "Site Scholar"],
    C.DIPLOMACY: ["Envoy", "Broker", "Mediator"],
}
CREWS = {
    C.GATHERING: ["Haul", "Harvest", "Quarry"],
    C.SCOUTING: ["Horizon", "Survey", "Vanguard"],
    C.BUILDING: ["Mason", "Works", "Keystone"],
    C.COMBAT: ["Watch", "Shield", "Bulwark"],
    C.STRATEGY: ["Council", "Compass", "Design"],
    C.DIPLOMACY: ["Accord", "Embassy", "Exchange"],
}


@dataclass
class Position:
    """A gap worth filling, before it becomes a concrete blueprint."""

    goal: Goal
    title: str
    turns: float
    missing_tool: Tool | None = None
    parent_task: str | None = None
    objective_id: str | None = None
    lead: bool = False


@dataclass
class StaffingPlan:
    assessment: StaffingAssessment
    action: Spawn | None = None
    withdraw: Withdraw | None = None
    fetch_funds: bool = False
    net: float = 0
    positions: list[Position] = field(default_factory=list)


def describe(goal: Goal) -> str:
    amount = f"{goal.amount:g}"
    match goal.kind:
        case G.GATHER:
            return f"Bring {amount} {goal.resource.value if goal.resource else 'materials'} to the stores"
        case G.EXPLORE:
            where = f" around {goal.region[0]},{goal.region[1]}" if goal.region else ""
            return f"Survey {amount} new tiles{where}"
        case G.BUILD:
            return f"Put {amount} work into construction"
        case G.DEFEND:
            return "Protect our people and stores"
        case G.SITE:
            return "Open the ancient site"
        case G.LEAD:
            return f"See {amount} delegated tasks through"
        case _:
            return f"Secure {amount} agreements"


def horizon(s: Situation) -> float:
    return max(4.0, min(22.0, s.obs.turns_left * 0.7))


def workload(s: Situation) -> list[Position]:
    """Everything I am answerable for, as separate pieces of work measured in agent-turns."""
    obs = s.obs
    work: list[Position] = []
    span = horizon(s)
    scarcest = max(s.urgency, key=lambda k: (s.urgency[k], k))

    def remaining(goal: Goal, left: float) -> Goal:
        """What is left of a goal, made specific enough to hand to someone else."""
        change: dict = {"amount": max(1, left)}
        if goal.kind == G.GATHER and goal.resource is None:
            change["resource"] = scarcest
        return goal.model_copy(update=change)

    for task in s.duties:
        left = task.goal.amount - task.progress
        turns = left / PACE[task.goal.kind]
        rush = min(1.6, span / max(3.0, task.deadline - obs.turn))
        work.append(Position(remaining(task.goal, left), task.title, turns * rush,
                             parent_task=task.id))
    for aim in s.aims:
        if aim.goal.kind in (G.LEAD, G.DIPLOMACY):
            continue
        left = aim.goal.amount - aim.progress
        work.append(Position(remaining(aim.goal, left), aim.title,
                             left / PACE[aim.goal.kind] * (0.4 + 0.5 * aim.priority), objective_id=aim.id))

    if obs.leads_org or obs.team is None:
        for kind, missing in sorted(s.deficits.items()):
            if missing >= 3:
                goal = Goal(kind=G.GATHER, amount=missing, resource=kind)
                work.append(Position(goal, describe(goal), missing / PACE[G.GATHER]))
        if s.home and obs.org_level < obs.stage.level and s.ready_to_build:
            goal = Goal(kind=G.BUILD, amount=max(6, s.home.work_left))
            work.append(Position(goal, describe(goal), goal.amount / PACE[G.BUILD]))
        blind = [k for k, v in s.deficits.items() if v > 5 and not s.best_node(k)]
        if blind or obs.explored_fraction < 0.3:
            goal = Goal(kind=G.EXPLORE, amount=45, region=s.edge_of_map())
            work.append(Position(goal, describe(goal), 5 + 5 * len(blind)))
        danger = sum(t.strength for t in obs.threats)
        if danger:
            goal = Goal(kind=G.DEFEND, amount=max(12, sum(t.hp for t in obs.threats)))
            work.append(Position(goal, describe(goal), 4 + danger / 3))
        for site in obs.sites[:1]:
            goal = Goal(kind=G.SITE, amount=max(1, site.remaining), target_id=site.id)
            work.append(Position(goal, f"Open the {site.name}", site.remaining / PACE[G.SITE] * 0.6))
    elif obs.leads_team and obs.team.objective:
        left = max(1, obs.team.objective.amount - obs.team.objective_progress)
        goal = remaining(obs.team.objective, left)
        work.append(Position(goal, obs.team.objective_title or describe(goal), left / PACE[goal.kind] * 0.8))
    return work


def _crew(s: Situation) -> list[tuple[dict[Capability, float], list[Tool]]]:
    """Whose hands are already on my work."""
    obs = s.obs
    if obs.leads_org:
        others = [a for a in obs.agents if a.org_id == obs.org_id]
    else:
        others = list(obs.subordinates)
    return [(a.skills, a.tools) for a in others]


def supply(s: Situation, work: list[Position]) -> dict[Capability, float]:
    """Spread each person over the work in proportion to what they are good at."""
    span = horizon(s)
    needed = {CAPABILITY_OF[p.goal.kind] for p in work}
    capacity: dict[Capability, float] = defaultdict(float)
    people = [(s.me.skills, s.me.tools, 0.8), *((k, t, 0.65) for k, t in _crew(s))]
    for skills, _, effort in people:
        relevant = {c: skills.get(c, 0.05) ** 2 for c in needed}
        pool = sum(relevant.values()) or 1
        for capability, weight in relevant.items():
            pace = 0.35 + 0.75 * skills.get(capability, 0.05)
            capacity[capability] += span * effort * pace * weight / pool
    return capacity


def assess(s: Situation) -> StaffingPlan:
    obs = s.obs
    limits = obs.limits
    span = horizon(s)
    work = workload(s)
    capacity = supply(s, work)
    demand: dict[Capability, float] = defaultdict(float)
    for piece in work:
        demand[CAPABILITY_OF[piece.goal.kind]] += piece.turns

    tools = set(s.me.tools)
    for _, held in _crew(s):
        tools.update(held)
    for piece in work:
        needed = tool_needed(piece.goal)
        if needed and needed not in tools:
            piece.missing_tool = needed

    unit = total(limits.unit_cost)
    upkeep = span * (obs.economy.upkeep + 2.2) / obs.economy.food_energy
    hunger = max(0.0, 2.0 - s.food_per_head) if s.home else 0
    price = (unit + 2.5) / PACE[G.GATHER] + 0.45 * upkeep + 4 * hunger
    price *= 0.7 + 0.5 * s.traits.caution
    leverage = s.me.memory.lessons.delegation * (0.7 + 0.35 * s.me.skill(C.STRATEGY) + 0.25 * s.traits.ambition)

    remaining = {c: demand[c] - capacity[c] for c in demand}
    share = {id(p): p.turns / max(1e-6, demand[CAPABILITY_OF[p.goal.kind]]) for p in work}
    chosen: list[Position] = []
    benefit_total = 0.0
    best_net = -price
    for _ in range(max(1, limits.slots)):
        ranked = []
        for piece in work:
            capability = CAPABILITY_OF[piece.goal.kind]
            gap = max(0.0, remaining[capability]) * share[id(piece)] ** 0.5
            closes = min(gap, span * 0.75)
            tool_bonus = 9 if piece.missing_tool and piece.missing_tool not in {tool_needed(c.goal) for c in chosen} else 0
            ranked.append((closes * leverage + tool_bonus, piece))
        if not ranked:
            break
        worth, piece = max(ranked, key=lambda pair: (pair[0], pair[1].title))
        best_net = max(best_net, worth - price)
        if worth <= price:
            break
        chosen.append(piece)
        benefit_total += worth
        remaining[CAPABILITY_OF[piece.goal.kind]] -= span * 0.75
        if len(chosen) >= min(4, limits.slots or 4):
            break

    missing = sorted({p.missing_tool.value for p in work if p.missing_tool})
    assessment = StaffingAssessment(
        demand={c: round(v, 1) for c, v in demand.items()},
        capacity={c: round(capacity[c], 1) for c in demand},
        missing=missing,
        benefit=round(benefit_total, 1),
        cost=round(price * max(1, len(chosen)), 1),
        wanted=len(chosen),
    )
    plan = StaffingPlan(assessment, net=benefit_total - price * len(chosen) if chosen else best_net)
    if not chosen:
        assessment.verdict = "I can handle this with what I have."
        return plan
    if not limits.allowed:
        assessment.verdict = f"I need help but cannot create anyone: {limits.blocked_by}."
        return plan

    positions = _organize(s, chosen)
    funds, withdraw = _funds(s, len(positions))
    affordable = int(min(
        [funds.get(k, 0) // v for k, v in limits.unit_cost.items() if v > 0] or [len(positions)]
    ))
    if s.me.energy < limits.energy_cost + 12:
        assessment.verdict = "I need help, but I am too tired to raise anyone now."
        return plan
    if affordable < 1:
        stores = obs.org_stock
        plan.fetch_funds = bool(s.home and not s.at_home
                                and all(stores.get(k, 0) > v * 1.5 for k, v in limits.unit_cost.items()))
        assessment.verdict = "I need help but cannot pay for it yet."
        return plan
    positions = positions[: min(affordable, limits.slots)]
    plan.positions = positions
    plan.withdraw = withdraw
    plan.action = _compose(s, positions, funds)
    if plan.action is None:
        assessment.verdict = "There is no room for more people."
        return plan
    roles = ", ".join(b.role for b in plan.action.blueprints)
    assessment.verdict = f"Creating {len(positions)} ({roles}) is worth more than it costs."
    return plan


def _organize(s: Situation, chosen: list[Position]) -> list[Position]:
    """Turn the gaps into posts. Large pieces go to someone who may build a crew of their own."""
    span = horizon(s)
    posts: list[Position] = []
    seen: dict[int, Position] = {}
    for piece in chosen:
        if id(piece) in seen and s.obs.limits.depth_left >= 2 and s.me.skill(C.STRATEGY) + s.traits.ambition > 0.8:
            seen[id(piece)].lead = True  # one responsible lead instead of several parallel workers
            continue
        post = Position(piece.goal.model_copy(), piece.title, piece.turns, piece.missing_tool, piece.parent_task,
                        piece.objective_id)
        seen.setdefault(id(piece), post)
        posts.append(post)
    counts: dict[str, int] = defaultdict(int)
    for post in posts:
        counts[post.title] += 1
    for post in posts:
        workload_cap = span * PACE[post.goal.kind] * (1.7 if post.lead else 0.85)
        amount = min(post.goal.amount / counts[post.title], workload_cap)
        post.goal.amount = float(max(1, round(amount)))
    return posts


def _funds(s: Situation, count: int) -> tuple[Stock, Withdraw | None]:
    """What I can spend: my own goods, topped up from the stores if I am standing there."""
    funds = dict(s.me.inventory)
    if not s.at_home or not s.home or s.home.stock is None:
        return funds, None
    allowance = 1e9 if s.obs.leads_org else s.obs.economy.withdraw_allowance
    room = s.obs.capacity - s.me.carrying()
    draw: Stock = {}
    for kind, unit in s.obs.limits.unit_cost.items():
        want = unit * count + (3 if kind == R.FOOD else 0)
        spare = s.home.stock.get(kind, 0) - (s.obs.org_size if kind == R.FOOD else 0)
        amount = int(10 * min(max(0, want - funds.get(kind, 0)), max(0, spare), allowance, room)) / 10
        if amount >= 0.5:
            draw[kind] = amount
            allowance -= amount
            room -= amount
            funds[kind] = funds.get(kind, 0) + amount
    return funds, Withdraw(settlement_id=s.home.id, items=draw) if draw else None


def design(s: Situation, post: Position) -> AgentBlueprint:
    """Shape an agent around a post, within the skill and tool budgets."""
    rng, rules = s.rng, s.obs.spawning
    capability = CAPABILITY_OF[post.goal.kind]
    if post.goal.kind == G.SITE:
        site = next((x for x in s.obs.sites if x.id == post.goal.target_id), None)
        capability = site.capability if site else C.STRATEGY

    weights = {c: rng.uniform(0.05, 0.2) for c in C}
    weights[capability] = rng.uniform(0.8, 0.95)
    support = {C.GATHERING: C.SCOUTING, C.SCOUTING: C.GATHERING, C.BUILDING: C.GATHERING, C.COMBAT: C.SCOUTING,
               C.STRATEGY: C.BUILDING, C.DIPLOMACY: C.STRATEGY}[capability]
    weights[support] = rng.uniform(0.35, 0.55)
    if post.lead:
        weights[C.STRATEGY] = max(weights[C.STRATEGY], rng.uniform(0.45, 0.65))
    scale = min(1.0, rules.skill_budget / sum(weights.values()))
    skills = {c: round(max(0, w * scale - 0.005), 2) for c, w in weights.items()}

    wish: list[Tool] = []
    needed = tool_needed(post.goal)
    if needed:
        wish.append(needed)
    wish += {
        C.GATHERING: [T.SATCHEL, T.AXE if post.goal.resource == R.FOOD else T.SPEAR],
        C.SCOUTING: [T.COMPASS, T.SPEAR, T.PICKAXE],
        C.BUILDING: [T.TOOLKIT, T.AXE, T.SATCHEL],
        C.COMBAT: [T.SPEAR, T.COMPASS],
        C.STRATEGY: [T.COMPASS, T.TOOLKIT],
        C.DIPLOMACY: [T.SEAL, T.COMPASS],
    }[capability]
    tools = list(dict.fromkeys(wish))[: rules.max_tools]

    # Creators differ: cautious ones want reliable people, ambitious ones want drive.
    mine = s.traits
    def trait(centre: float) -> float:
        return round(min(1, max(0, centre + rng.uniform(-0.28, 0.28))), 2)

    personality = Personality(
        ambition=trait(0.35 + 0.25 * mine.ambition + (0.2 if post.lead else 0)),
        sociability=trait(0.35 + 0.3 * mine.sociability),
        loyalty=trait(0.4 + 0.3 * mine.caution),
        caution=trait(0.3 if capability == C.COMBAT else 0.5),
        curiosity=trait(0.8 if capability == C.SCOUTING else 0.4),
        generosity=trait(0.25 + 0.45 * mine.generosity),
    )
    key = post.goal.resource.value if post.goal.kind == G.GATHER and post.goal.resource else capability
    role = rng.choice(ROLES[key])
    if post.lead:
        role = f"{role} Lead"
    pace = PACE[post.goal.kind] * (0.9 if not post.lead else 1.3)
    duration = int(max(8, min(45, post.goal.amount / pace * 1.5 + 6)))
    lasting = post.goal.model_copy(update={"amount": float(round(post.goal.amount * 1.5)), "target_id": None,
                                           "region": None})
    if lasting.kind == G.SITE:
        lasting = Goal(kind=G.EXPLORE, amount=30)
    return AgentBlueprint(
        role=role,
        skills=skills,
        tools=tools,
        personality=personality,
        objective_title=describe(lasting),
        objective=lasting,
        task=TaskSpec(title=describe(post.goal) if post.goal.kind != G.SITE else post.title, goal=post.goal,
                      duration=duration, parent_task=post.parent_task, objective_id=post.objective_id),
    )


def _compose(s: Situation, posts: list[Position], funds: Stock) -> Spawn | None:
    obs = s.obs
    blueprints = [design(s, post) for post in posts]
    spare = {k: funds.get(k, 0) - v * len(posts) for k, v in obs.limits.unit_cost.items()}
    for blueprint, post in zip(blueprints, posts, strict=True):
        # Seed a lead with enough to hire its first recruit; feed everyone else for the road.
        food = min(2.0 + (obs.limits.unit_cost.get(R.FOOD, 0) if post.lead else 0), max(0, spare.get(R.FOOD, 0) - 1))
        wood = min(obs.limits.unit_cost.get(R.WOOD, 0), max(0, spare.get(R.WOOD, 0))) if post.lead else 0
        gift = {R.FOOD: round(food, 1), R.WOOD: round(wood, 1)}
        blueprint.endowment = {k: v for k, v in gift.items() if v > 0}
        for kind, amount in blueprint.endowment.items():
            spare[kind] -= amount

    size, cap = len(obs.team.members) if obs.team else 1, obs.spawning.max_team_size
    if obs.team is None or (obs.leads_team and size + len(posts) <= cap):
        placement = "my_team"
    else:
        placement = "new_team"
        if len(posts) + (0 if obs.leads_team else 1) > cap:
            return None
    main = CAPABILITY_OF[posts[0].goal.kind]
    name = f"{s.me.name}'s {s.rng.choice(CREWS[main])}"
    gaps = ", ".join(dict.fromkeys(CAPABILITY_OF[p.goal.kind].value for p in posts))
    lacking = dict.fromkeys(p.missing_tool.value for p in posts if p.missing_tool)
    tools = " or ".join(f"{'an' if t[0] in 'aeiou' else 'a'} {t}" for t in lacking)
    reason = f"I am short of {gaps}" + (f" and nobody around me carries {tools}" if tools else "")
    return Spawn(blueprints=blueprints, placement=placement, team_name=name, rationale=f"{reason}.")
