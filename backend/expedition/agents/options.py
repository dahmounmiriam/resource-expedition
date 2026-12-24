"""Primary options: concrete things this agent could do now, and how much each appeals to it."""

from __future__ import annotations

from dataclasses import dataclass

from ..domain.actions import (
    Attack,
    Build,
    FoundSettlement,
    Gather,
    Guard,
    Move,
    PrimaryAction,
    Raid,
    Rest,
    Retire,
    Spawn,
    WorkSite,
)
from ..domain.enums import Capability, GoalKind, Resource, Tool
from ..domain.models import Goal, distance
from .situation import Situation, tool_needed
from .staffing import StaffingPlan

C, R, T, G = Capability, Resource, Tool, GoalKind

PLACE_NAMES = ["Lantern Rest", "Saltmarch", "Briar Hold", "Kestrel Landing", "Fallow Point", "Amber Ford",
               "Thistle Gate", "Northlight", "Quiet Harbor", "Cinder Hill"]


@dataclass
class Choice:
    label: str
    score: float
    action: PrimaryAction
    why: str = ""


def _head_home(s: Situation, label: str, score: float, why: str) -> Choice | None:
    return Choice(label, score, Move(target=s.home.pos), why) if s.home and not s.at_home else None


def pursue(s: Situation, goal: Goal, weight: float, why: str) -> Choice | None:
    """The next concrete step towards a goal, or None if I cannot help with it myself."""
    obs, me = s.obs, s.me
    match goal.kind:
        case G.EXPLORE:
            target = s.edge_of_map(goal.region)
            if target is None:
                return None
            return Choice("survey new ground", weight * (0.75 + 0.45 * me.skill(C.SCOUTING)), Move(target=target), why)

        case G.GATHER:
            kinds = [goal.resource] if goal.resource else sorted(s.deficits, key=lambda k: -s.urgency[k]) or [R.FOOD]
            for kind in kinds:
                if not s.can_gather(kind):
                    continue
                held = s.held(kind) - (s.food_reserve if kind == R.FOOD else 0)
                enough = goal.resource is not None and held >= goal.amount
                if s.home and not s.at_home and held >= 1 and (s.load >= 0.75 or enough):
                    return Choice(f"carry {kind.value} home", weight + 6, Move(target=s.home.pos), why)
                node = s.best_node(kind)
                if node is None:
                    continue
                skill = 0.72 + 0.4 * me.skill(C.GATHERING)
                if kind == R.WOOD and T.AXE not in me.tools:
                    skill *= 0.75
                if s.full:
                    continue
                if node.distance <= 1:
                    return Choice(f"gather {kind.value}", weight * skill + 5, Gather(node_id=node.id), why)
                return Choice(f"travel to {kind.value}", weight * skill - 0.9 * node.distance, Move(target=node.pos), why)
            target = s.edge_of_map()
            name = goal.resource.value if goal.resource else "materials"
            if goal.resource and not s.can_gather(goal.resource):
                return None
            return Choice(f"look for {name}", weight * 0.8, Move(target=target), why) if target else None

        case G.BUILD:
            if s.home is None:
                return found(s, weight)
            if T.TOOLKIT not in me.tools or not s.home.next_cost:
                return None
            stock = s.home.stock or {}
            short = {} if s.home.under_way else {
                k: v - stock.get(k, 0) for k, v in s.home.next_cost.items() if stock.get(k, 0) < v
            }
            mine = [k for k in short if s.can_gather(k)]
            if short:
                if not mine:
                    return None
                kind = max(mine, key=lambda k: (short[k], k))
                step = pursue(s, Goal(kind=G.GATHER, amount=max(1, short[kind]), resource=kind), weight * 0.85, why)
                if step:
                    step.label += " for construction"
                return step
            pull = weight * (0.75 + 0.45 * me.skill(C.BUILDING))
            if s.at_home:
                return Choice("build", pull + 4, Build(settlement_id=s.home.id), why)
            return _head_home(s, "go home to build", pull - 0.8 * s.home.distance, why)

        case G.DEFEND:
            foe = min(obs.threats, key=lambda t: (t.distance, t.id), default=None)
            if foe and s.vigor > 0.35:
                pull = weight * (0.55 + 0.7 * s.fight())
                if foe.distance <= 1:
                    return Choice(f"fight the {foe.name}", pull + 10, Attack(threat_id=foe.id), why)
                return Choice(f"intercept the {foe.name}", pull - foe.distance, Move(target=foe.pos), why)
            if s.home is None:
                return None
            if s.at_home:
                return Choice("stand guard", weight * 0.55, Guard(settlement_id=s.home.id), why)
            return _head_home(s, "return to guard", weight * 0.5, why)

        case G.SITE:
            site = next((x for x in obs.sites if goal.target_id in (None, x.id)), None)
            if not site:
                return None
            pull = weight * (0.7 + 0.45 * me.skill(site.capability)) + 4 * min(2, site.present)
            if site.distance <= 1:
                return Choice(f"work on the {site.name}", pull, WorkSite(site_id=site.id), why)
            return Choice(f"travel to the {site.name}", pull - 0.9 * site.distance, Move(target=site.pos), why)
    return None  # leading and diplomacy happen through people, not hands


def found(s: Situation, weight: float) -> Choice | None:
    """Give the group a home, somewhere food and wood are close."""
    obs = s.obs
    if s.home:
        return None
    ruin = next((x for x in obs.settlements if x.org_id is None), None)
    if ruin:
        if ruin.distance <= 1:
            return Choice(f"claim {ruin.name}", weight + 10, FoundSettlement(name=ruin.name), "It stands empty.")
        return Choice(f"travel to {ruin.name}", weight - ruin.distance, Move(target=ruin.pos), "It stands empty.")
    if s.held(R.WOOD) < obs.economy.settlement_wood:
        step = pursue(s, Goal(kind=G.GATHER, amount=obs.economy.settlement_wood, resource=R.WOOD), weight * 0.85,
                      "We need timber for a settlement.")
        return step
    crowded = any(x.distance < 4 for x in obs.settlements)
    larder = [n for n in obs.nodes if n.kind in (R.FOOD, R.WOOD)]
    good = {n.kind for n in larder if n.distance <= 3}
    if not crowded and (len(good) == 2 or (good and obs.turn > 6)):
        name = s.rng.choice(PLACE_NAMES)
        if s.obs.turn > 40:
            name = f"{s.me.name}'s {name.split()[0]}"
        return Choice("found a settlement", weight + 8, FoundSettlement(name=name), "Food and timber are close by.")
    if crowded and obs.frontier:
        far = max(obs.frontier, key=lambda p: min(distance(p, x.pos) for x in obs.settlements))
        return Choice("seek a site for a settlement", weight * 0.8, Move(target=far), "This land is taken.")
    if larder:
        return Choice("seek a site for a settlement", weight * 0.8, Move(target=larder[0].pos), "Closer to food.")
    target = s.edge_of_map()
    return Choice("seek a site for a settlement", weight * 0.7, Move(target=target), "Nothing suitable yet.") if target else None


def choices(s: Situation, staffing: StaffingPlan) -> list[Choice]:
    obs, me, p = s.obs, s.me, s.traits
    found_choices: list[Choice | None] = []
    add = found_choices.append

    # Staying alive.
    meals = s.held(R.FOOD)
    hunger = max(0.0, 0.62 - s.vigor)
    if meals < 1.5 and hunger > 0:
        if s.home and s.home.stock and s.home.stock.get(R.FOOD, 0) > 1:
            add(_head_home(s, "go home to eat", 60 + 70 * hunger, "I am running low."))
        node = s.best_node(R.FOOD)
        if node:
            action = Gather(node_id=node.id) if node.distance <= 1 else Move(target=node.pos)
            add(Choice("find food", 58 + 70 * hunger - node.distance, action, "I am running low."))
    tired = max(0.0, 0.4 - s.vigor)
    add(Choice("rest", 6 + (130 * tired if meals < 0.5 else 20 * tired), Rest(), "I need to recover."))

    # Danger close by.
    for threat in obs.threats:
        if threat.distance <= 2:
            nerve = s.fight() * (0.5 + s.vigor)
            if nerve > 0.35:
                step = Attack(threat_id=threat.id) if threat.distance <= 1 else Move(target=threat.pos)
                add(Choice(f"face the {threat.name}", 38 + 50 * nerve, step, "Someone has to stop them."))
            if nerve < 0.6 or s.vigor < 0.4:
                away = (min(max(2 * me.pos[0] - threat.pos[0], 0), 10**6), max(2 * me.pos[1] - threat.pos[1], 0))
                shelter = s.home.pos if s.home and distance(s.home.pos, threat.pos) > 2 else None
                target = shelter or min(obs.frontier or [me.pos], key=lambda q: distance(q, away))
                add(Choice(f"avoid the {threat.name}", 30 + 45 * p.caution * (1.3 - nerve), Move(target=target),
                           "I am no match for them."))

    # Commitments, own aims, the team's aim and the common goal all compete.
    for task in s.duties:
        left = max(1, task.goal.amount - task.progress)
        rush = 8 if task.deadline - obs.turn < 8 else 0
        pay = min(12, sum(task.reward.values()))
        trust = me.memory.trust.get(task.issuer, 0)
        add(pursue(s, task.goal.model_copy(update={"amount": left}), 48 + 14 * p.loyalty + 8 * trust + rush + pay,
                   f"I agreed to: {task.title}."))
    for aim in s.aims:
        left = max(1, aim.goal.amount - aim.progress)
        idle_pile = aim.goal.resource is not None and s.urgency.get(aim.goal.resource, 0) == 0
        add(pursue(s, aim.goal.model_copy(update={"amount": left}),
                   38 + 18 * aim.priority + 4 * p.ambition - (13 if idle_pile else 0),
                   f"My own aim: {aim.title}."))
    if obs.team and obs.team.objective:
        add(pursue(s, obs.team.objective, 32 + 16 * p.loyalty, f"The team's aim: {obs.team.objective_title}."))
    for kind, urgency in sorted(s.urgency.items()):
        if urgency > 0.05:
            boost = 22 if kind == R.FOOD and s.home and s.food_per_head < 1.5 else 0
            add(pursue(s, Goal(kind=G.GATHER, amount=max(1, s.deficits[kind]), resource=kind),
                       26 + 26 * urgency * (0.6 + 0.4 * p.loyalty) + boost, f"We are short of {kind.value}."))
    if obs.org_level < obs.stage.level:
        if s.home is None:
            lead = obs.leads_org or obs.team is None
            add(found(s, 46 + 14 * p.ambition + (8 if lead else 0)))
        else:
            add(pursue(s, Goal(kind=G.BUILD, amount=max(1, s.home.work_left)), 44 + 10 * p.loyalty,
                       "The settlement has to grow."))
    for site in obs.sites:
        reachable = 1 + site.present >= site.crew or p.sociability > 0.4
        if reachable:
            add(pursue(s, Goal(kind=G.SITE, amount=site.remaining, target_id=site.id),
                       30 + 12 * p.curiosity, f"The {site.name} could hold something valuable."))
    blind = sum(1 for k, v in s.deficits.items() if v > 5 and s.can_gather(k) and not s.best_node(k))
    add(pursue(s, Goal(kind=G.EXPLORE, amount=20),
               20 + 26 * p.curiosity * (1 - obs.explored_fraction) + 9 * blind, "There is more out there."))

    # Taking instead of making.
    # A raider lies low for a while, whether the last raid worked or not.
    burned = any((e.kind == "raid_done" or (e.kind == "setback" and "raid" in e.text)) and obs.turn - e.turn < 15
                 for e in me.memory.episodes)
    if obs.social.allow_raids and me.skill(C.COMBAT) >= 0.35 and s.vigor > 0.5 and not burned:
        for target in obs.settlements:
            org = next((o for o in obs.orgs if o.id == target.org_id), None)
            if target.mine or target.allied or org is None or org.allied:
                continue
            need = max(s.urgency.values(), default=0)
            appetite = 18 + 34 * p.ambition - 26 * p.loyalty * 0.5 - 42 * max(-0.5, org.trust) + 16 * need - 14 * p.caution
            step = Raid(settlement_id=target.id) if target.distance <= 1 else Move(target=target.pos)
            add(Choice(f"raid {target.name}", appetite - target.distance, step, f"{org.name} has what we lack."))

    # Creating others.
    if staffing.action:
        add(Choice(_spawn_label(staffing.action), 46 + min(42, 1.5 * staffing.net), staffing.action,
                   staffing.action.rationale))
    elif staffing.fetch_funds:
        add(_head_home(s, "go home to fund recruits", 40 + min(20, staffing.net), "I need more hands."))

    # Moving on.
    settled = not s.aims and not s.duties and not obs.issued_tasks and not obs.subordinates
    if settled and me.generation > 0 and obs.turn - me.created_turn > 20:
        content = 26 + 30 * (1 - p.ambition) + (14 if s.food_per_head < 1.5 else 0) + (8 if obs.team is None else 0)
        add(Choice("retire", content, Retire(reason="its work was done"), "I have done what I was made for."))
    if s.home and s.at_home and any(t.distance <= 6 for t in obs.threats):
        add(Choice("stand guard", 34 + 16 * p.loyalty, Guard(settlement_id=s.home.id), "Danger is near our home."))

    result: dict[str, Choice] = {}
    for choice in found_choices:
        if choice is None:
            continue
        steady = 7 if choice.label == me.intent else 0  # finish what was started unless something matters more
        choice.score = round(choice.score + steady + s.rng.uniform(-3, 3), 1)
        if choice.label not in result or result[choice.label].score < choice.score:
            result[choice.label] = choice
    return sorted(result.values(), key=lambda c: (-c.score, c.label))


def _spawn_label(action: Spawn) -> str:
    return f"create {', '.join(b.role for b in action.blueprints)}"


__all__ = ["Choice", "choices", "found", "pursue", "tool_needed"]
