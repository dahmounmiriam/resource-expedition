"""The built-in reasoner. Works without any API key and is fully deterministic for a seed.

It is not a script: there is no list of what should happen when. Every turn it
derives options from the agent's own beliefs, duties, aims and temperament, scores
them, and takes the most appealing one.
"""

from __future__ import annotations

from ..domain.actions import Decision, Move, Option, Spawn, Withdraw
from ..domain.enums import Capability, GoalKind, Resource
from ..domain.models import Goal, Objective, Stock
from ..domain.observation import Observation, Outcome, Reflection
from .options import Choice
from .situation import Situation
from .social import impulses
from .staffing import StaffingPlan, describe

C, R, G = Capability, Resource, GoalKind


def commit(s: Situation, staffing: StaffingPlan, ranked: list[Choice], pick: Choice | None = None) -> Decision:
    """Turn the chosen option into a complete decision, with everything said alongside it."""
    choice = pick or ranked[0]
    spawning = isinstance(choice.action, Spawn)
    decision = Decision(
        primary=choice.action,
        minor=impulses(s, staffing, savings(s, staffing), spawning),
        thought=thought(s, staffing, choice),
        intent=choice.label[:120],
        options=[Option(label=c.label, score=c.score) for c in ranked[:5]],
        staffing=staffing.assessment,
        new_objectives=new_aims(s),
    )
    if isinstance(choice.action, Move) and s.at_home and s.held(R.FOOD) < 1.5:
        _pack_lunch(s, decision)
    return decision


def _pack_lunch(s: Situation, decision: Decision) -> None:
    stock = (s.home.stock or {}).get(R.FOOD, 0) if s.home else 0
    if s.home and stock > 4 and not any(isinstance(a, Withdraw) for a in decision.minor):
        take = round(min(3.0, stock / 4), 1)
        decision.minor = [Withdraw(settlement_id=s.home.id, items={R.FOOD: take}), *decision.minor][
            : s.obs.social.minor_actions_per_turn]


def savings(s: Situation, staffing: StaffingPlan) -> Stock:
    """Goods to hold back from the stores because I mean to hire with them."""
    keep: Stock = {}
    if staffing.assessment.wanted and staffing.action is None and s.obs.limits.allowed:
        keep = dict(s.obs.limits.unit_cost)
    if s.home is None:
        keep[R.WOOD] = max(keep.get(R.WOOD, 0), s.obs.economy.settlement_wood)
    return keep


def thought(s: Situation, staffing: StaffingPlan, choice: Choice) -> str:
    parts = [choice.why] if choice.why else []
    if isinstance(choice.action, Spawn):
        a = staffing.assessment
        parts.append(f"New hands should bring {a.benefit:g} turns of work for {a.cost:g}.")
    elif staffing.assessment.wanted and staffing.action is None:
        parts.append(staffing.assessment.verdict)
    parts.append(f"So I will {choice.label}.")
    return " ".join(parts)


def new_aims(s: Situation) -> list[Objective]:
    """When its goals are met an agent sets new ones, coloured by who it is."""
    if s.aims:
        return []
    me, p, obs = s.me, s.traits, s.obs
    if s.duties and p.ambition < 0.6:
        return []
    kind = max(s.urgency, key=lambda k: (s.urgency[k], k))
    appeal = {
        G.EXPLORE: (p.curiosity * me.skill(C.SCOUTING) * (1.6 - 1.6 * obs.explored_fraction),
                    Goal(kind=G.EXPLORE, amount=35)),
        G.GATHER: (0.75 * me.skill(C.GATHERING) + 0.4 * s.urgency[kind],
                   Goal(kind=G.GATHER, amount=35, resource=kind if s.can_gather(kind) else R.FOOD)),
        G.BUILD: (me.skill(C.BUILDING) * (1.1 if obs.org_level < obs.stage.level else 0.3), Goal(kind=G.BUILD, amount=22)),
        G.DEFEND: (me.skill(C.COMBAT) * (1.2 if obs.threats else 0.5), Goal(kind=G.DEFEND, amount=30)),
        G.LEAD: (p.ambition * me.skill(C.STRATEGY) * 1.3, Goal(kind=G.LEAD, amount=4)),
        G.DIPLOMACY: (p.sociability * me.skill(C.DIPLOMACY) * (1.1 if obs.leads_org and obs.orgs else 0.1),
                      Goal(kind=G.DIPLOMACY, amount=2)),
    }
    best = max(appeal, key=lambda k: (appeal[k][0], k))
    drive = appeal[best][0]
    if drive < 0.32 - 0.12 * p.ambition:  # nothing calls; a settled agent may simply finish
        return []
    goal = appeal[best][1]
    return [Objective(id="new", title=describe(goal), goal=goal, priority=round(min(1, 0.3 + 0.6 * drive), 2))]


# --- learning ----------------------------------------------------------------------

# kind -> (change in trust per unit of value, salience, change in confidence to delegate)
_LESSONS: dict[str, tuple[float, float, float]] = {
    "gift": (0.05, 0.4, 0),
    "task_rewarded": (0.03, 0.4, 0),
    "task_done": (0.04, 0.3, 0),
    "delegate_delivered": (0.14, 0.5, 0.07),
    "delegate_failed": (0.12, 0.6, 0.06),
    "delegate_refused": (0.2, 0.5, 0.05),
    "delegate_accepted": (0.1, 0.2, 0),
    "counter_refused": (0.24, 0.5, 0),
    "counter_accepted": (0.15, 0.4, 0),
    "invite_accepted": (0.3, 0.4, 0),
    "invite_declined": (0.25, 0.3, 0),
    "member_left": (0.5, 0.6, 0.04),
    "betrayed": (0.7, 0.95, 0.05),
    "protected": (0.12, 0.5, 0),
    "worked_together": (0.2, 0.7, 0),
    "fair_trade": (0.2, 0.6, 0),
    "allied": (0.25, 0.8, 0),
    "alliance_declined": (0.3, 0.5, 0),
    "raided": (0.6, 0.95, 0),
    "raid_attempt": (0.5, 0.8, 0),
    "raid_done": (0, 0.7, 0),
    "crowded_out": (0.3, 0.2, 0),
    "reviewed": (0.12, 0.4, 0),
    "review_given": (0.08, 0.35, 0.1),
    "released": (0.5, 0.9, 0),
    "team_success": (0.12, 0.6, 0),
    "child_ended": (0, 0.8, 0.08),
    "creator_lost": (0, 0.8, 0),
    "promoted": (0, 0.7, 0),
    "objective_done": (0, 0.7, 0),
    "hurt": (0, 0.6, 0),
}


def reflect(obs: Observation, outcome: Outcome) -> Reflection:
    """Turn what happened into trust, confidence and memories, through the agent's temperament."""
    p = obs.me.personality
    result = Reflection()
    for event in outcome.experiences:
        weight, salience, delegation = _LESSONS.get(event.kind, (0.05, 0.3, 0))
        sting = 1.25 - 0.6 * p.loyalty if event.value < 0 else 0.75 + 0.5 * p.sociability
        if event.other and weight:
            size = max(-3.0, min(3.0, event.value))
            result.trust[event.other] = round(result.trust.get(event.other, 0) + weight * size * sting, 3)
        result.delegation += delegation * (1 if event.value > 0 else -1 if event.value < 0 else 0)
        if event.kind == "review_given":
            salience = 0.35 if event.value < -0.3 else 0.5
        result.episodes.append((event.kind, event.text, salience))
    if not outcome.ok and outcome.detail:
        result.episodes.append(("setback", f"I could not {outcome.action.replace('_', ' ')}: {outcome.detail}", 0.35))
    # Going hungry while the stores are run by someone else breeds resentment.
    if obs.me.energy < 12 and obs.team and obs.team.leader != obs.me.id:
        result.trust[obs.team.leader] = round(result.trust.get(obs.team.leader, 0) - 0.06, 3)
        result.episodes.append(("hunger", "I went hungry while others led", 0.5))
    # Shared membership slowly builds familiarity, up to a point.
    if obs.team and obs.turn % 6 == 0:
        for mate in obs.agents:
            if mate.team_id == obs.team.id and mate.trust < 0.45:
                result.trust[mate.id] = round(result.trust.get(mate.id, 0) + 0.02 + 0.02 * p.sociability, 3)
    return result
