"""Minor actions: how an agent deals with others.

Nobody obeys automatically. Offers are weighed against trust, fit, workload and
temperament, and may be accepted, haggled over or refused.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass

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
    MinorAction,
    OfferTask,
    ProposeAlliance,
    ProposeTrade,
    ReviewAgent,
    Say,
    Secede,
    SetTeamObjective,
    SettleCounter,
    TaskSpec,
    Withdraw,
)
from ..domain.enums import Capability, GoalKind, Resource, TaskStatus
from ..domain.models import Goal, Stock, Task, distance, total
from ..domain.observation import Subordinate
from .situation import CAPABILITY_OF, PACE, Situation, tool_needed
from .staffing import CREWS, ROLES, StaffingPlan, describe, horizon, workload

C, R, G = Capability, Resource, GoalKind


@dataclass
class Impulse:
    urgency: float
    action: MinorAction


def _pulse(s: Situation, period: int, salt: str) -> bool:
    """A steady personal rhythm, so agents do not all speak in the same turn."""
    return (s.obs.turn + zlib.crc32(f"{s.me.id}/{salt}".encode())) % period == 0


# --- body and goods ---------------------------------------------------------------


def upkeep(s: Situation, keep: Stock, spawning: bool) -> list[Impulse]:
    """Eat, hand in surplus, share. An agent about to hire leaves its funds alone."""
    obs, me = s.obs, s.me
    acts: list[Impulse] = []
    meals = s.held(R.FOOD)
    want = max(0.0, (0.88 - s.vigor) * obs.economy.max_energy / obs.economy.food_energy)
    if not spawning and s.vigor < 0.5 + 0.12 * s.traits.caution and want > 0:
        if meals < want and s.at_home and s.home and s.home.stock:
            spare = s.home.stock.get(R.FOOD, 0)
            take = int(10 * min(want - meals + 2, spare, obs.economy.withdraw_allowance,
                                obs.capacity - me.carrying())) / 10
            if take >= 0.5:
                acts.append(Impulse(100, Withdraw(settlement_id=s.home.id, items={R.FOOD: take})))
                meals += take
        if meals >= 0.5:
            acts.append(Impulse(99, Eat(amount=round(min(want, meals), 1))))
    if s.at_home and s.home and not spawning:
        surplus = {}
        for kind, amount in me.inventory.items():
            reserve = keep.get(kind, 0) + (s.food_reserve if kind == R.FOOD else 0)
            if amount - reserve >= 1:
                surplus[kind] = round(amount - reserve, 2)
        if surplus and total(surplus) >= 2:
            acts.append(Impulse(80, Deposit(settlement_id=s.home.id, items=surplus)))
    if not spawning and meals > s.food_reserve + 2:
        for other in obs.agents:
            close = other.pos and distance(other.pos, me.pos) <= 2
            if close and other.energy is not None and other.energy < 25 and s.traits.generosity > 0.3:
                acts.append(Impulse(70, Give(to=other.id, items={R.FOOD: 2.0})))
                break
    return acts


# --- being asked ---------------------------------------------------------------------


def appraise(s: Situation, task: Task) -> tuple[float, str]:
    """How much I want this work, and my main reservation about it."""
    me, p = s.me, s.traits
    trust = me.memory.trust.get(task.issuer, 0)
    close = task.issuer == me.parent_id or (s.obs.team is not None and s.obs.team.leader == task.issuer)
    skill = me.skill(CAPABILITY_OF[task.goal.kind])
    needed = tool_needed(task.goal)
    lacking = needed is not None and needed not in me.tools and not (task.goal.resource == R.WOOD)
    turns = (task.goal.amount - task.progress) / PACE[task.goal.kind]
    available = max(1, task.deadline - s.obs.turn)
    strain = max(0.0, turns / available - 1.1)
    busy = len(s.duties)
    score = 0.2 + 0.5 * trust + 0.55 * (skill - 0.35) + (0.3 * p.loyalty if close else 0)
    score += total(task.reward) / 18 - 0.3 * busy - 0.3 * strain - (0.35 * p.ambition * (1 - p.loyalty))
    reservations = {
        "I lack the tools for it": 1.0 if lacking else 0,
        "I already have my hands full": 0.35 * busy,
        "there is too little time": 0.4 * strain,
        "it is not what I am good at": max(0, 0.4 - skill),
        "I do not trust the arrangement": max(0, -trust),
        "it does not seem worth my while": 0.05,
        "I have plans of my own": 0.3 * p.ambition * (1 - p.loyalty),
    }
    if lacking:
        score -= 0.9 if s.obs.limits.depth_left == 0 else 0.45  # it could still be delegated onwards
    return score, max(reservations, key=lambda k: (reservations[k], k))


def answer_offers(s: Situation) -> list[Impulse]:
    acts: list[Impulse] = []
    p = s.traits
    for task in s.obs.my_tasks:
        if task.status != TaskStatus.OFFERED:
            continue
        score, doubt = appraise(s, task)
        bargain = p.ambition > p.generosity or p.loyalty < 0.4
        if score >= 0.34:
            answer = AnswerTask(task_id=task.id, answer="accept")
        elif score >= 0.08 and bargain and not task.trail:
            price = float(round(2 + task.goal.amount / PACE[task.goal.kind] * 0.18 + 3 * p.ambition))
            answer = AnswerTask(task_id=task.id, answer="counter", counter_reward={R.FOOD: price}, reason=doubt)
        elif score >= 0.2:
            answer = AnswerTask(task_id=task.id, answer="accept")
        else:
            answer = AnswerTask(task_id=task.id, answer="reject", reason=doubt)
        acts.append(Impulse(90, answer))
    for task in s.obs.issued_tasks:
        if task.status == TaskStatus.COUNTERED:
            price = total(task.reward)
            value = 2 + task.goal.amount / PACE[task.goal.kind] * 0.3 + 3 * s.traits.generosity
            can_pay = all(s.held(k) - (1 if k == R.FOOD else 0) >= v for k, v in task.reward.items())
            agree = can_pay and price <= value
            why = "" if agree else "I cannot spare that much" if not can_pay else "that is more than it is worth"
            acts.append(Impulse(88, SettleCounter(task_id=task.id, accept=agree, reason=why)))
    return acts


def answer_invites(s: Situation) -> list[Impulse]:
    acts: list[Impulse] = []
    p, obs = s.traits, s.obs
    for invite in obs.invites:
        alone = obs.team is None or (obs.org_size <= 1)
        gain = (0.3 if invite.has_settlement and not s.home else 0) + (0.12 if invite.size >= 2 else 0)
        score = 0.12 + 0.9 * invite.trust + 0.35 * p.sociability + gain - 0.5 * p.ambition
        if not alone:
            leader_trust = s.me.memory.trust.get(obs.team.leader, 0) if obs.team else 0
            score -= 0.45 + 0.4 * p.loyalty + 0.3 * leader_trust + (0.3 if obs.leads_team else 0)
        accept = score > 0.12
        reason = "we are stronger together" if accept else (
            "I would rather lead than follow" if p.ambition > 0.6 else "I am content where I am" if not alone
            else "I do not know you well enough")
        acts.append(Impulse(75, AnswerInvite(invite_id=invite.id, accept=accept, reason=reason)))
        if accept:
            break
    return acts


# --- leading -----------------------------------------------------------------------------


def _free(sub: Subordinate, s: Situation) -> bool:
    asked = {t.assignee for t in s.obs.issued_tasks}
    return sub.open_tasks == 0 and sub.id not in asked and (sub.energy is None or sub.energy > 25)


def delegate(s: Situation, staffing: StaffingPlan) -> list[Impulse]:
    """Offer open work to people who are free and suited to it, splitting my own tasks if that helps."""
    obs = s.obs
    if not obs.subordinates or s.me.skill(C.STRATEGY) + s.traits.ambition < 0.45:
        return []
    acts: list[Impulse] = []
    work = sorted(workload(s), key=lambda w: -w.turns)
    span = int(horizon(s))
    free = [x for x in obs.subordinates if _free(x, s)]
    refused = sum(1 for e in s.me.memory.episodes if e.kind == "delegate_refused" and obs.turn - e.turn < 8)
    for sub in free[: max(1, 3 - refused)]:
        best, fit = None, 0.42
        for piece in work:
            if piece.turns < 5:
                continue
            skill = sub.skills.get(CAPABILITY_OF[piece.goal.kind], 0.05)
            needed = tool_needed(piece.goal)
            if needed and needed not in sub.tools and piece.goal.resource != R.WOOD:
                skill -= 0.8
            pressing = skill + min(0.15, 0.004 * piece.turns)
            if pressing > fit:
                best, fit = piece, pressing
        if not best:
            continue
        amount = float(max(1, round(min(best.goal.amount, span * PACE[best.goal.kind] * 0.8))))
        goal = best.goal.model_copy(update={"amount": amount})
        reward: Stock = {}
        if s.traits.generosity > 0.55 and s.held(R.FOOD) > s.food_reserve + 3:
            reward = {R.FOOD: 2.0}
        spec = TaskSpec(title=best.title if goal.kind == G.SITE else describe(goal), goal=goal, reward=reward,
                        duration=max(10, int(amount / PACE[goal.kind] * 2) + 8), parent_task=best.parent_task,
                        objective_id=best.objective_id)
        acts.append(Impulse(60, OfferTask(assignee=sub.id, spec=spec)))
        best.turns -= span * 0.7
    return acts[:2]


def review(s: Situation) -> list[Impulse]:
    """Look at one person's results now and then, and keep, redirect or release them."""
    due = [x for x in s.obs.subordinates
           if x.age >= 9 and (s.obs.turn + zlib.crc32(f"{s.me.id}/{x.id}".encode())) % 11 == 0]
    acts: list[Impulse] = []
    for sub in due[:1]:
        done, lost = sub.tasks_completed, sub.tasks_failed + 0.5 * sub.tasks_rejected
        delivery = (done + 1) / (done + lost + 2)
        rating = round(min(1, max(0, 0.45 * min(1, sub.rate / 2.2) + 0.45 * delivery + 0.1 * (sub.trust + 1) / 2
                                  - 0.02 * sub.idle_turns)), 2)
        warned = sum(1 for e in s.me.memory.episodes if e.kind == "review_given" and sub.name in e.text and e.salience < 0.5)
        if rating < 0.26 and warned >= 1:
            verdict, note = "release", "It has not worked out."
        elif rating < 0.34:
            best = max(sub.skills, key=lambda c: (sub.skills[c], c))
            goal, role = _new_brief(s, best)
            acts.append(Impulse(55, ReviewAgent(agent_id=sub.id, verdict="modify", rating=rating, new_role=role,
                                                note="Let us try something that suits you better.",
                                                new_objective_title=describe(goal), new_objective=goal)))
            continue
        else:
            verdict, note = "retain", "Good work." if rating > 0.6 else "Keep going."
        acts.append(Impulse(55, ReviewAgent(agent_id=sub.id, verdict=verdict, rating=rating, note=note)))
    return acts


def _new_brief(s: Situation, best: Capability) -> tuple[Goal, str]:
    if best == C.GATHERING:
        kind = max(s.urgency, key=lambda k: (s.urgency[k], k))
        return Goal(kind=G.GATHER, amount=30, resource=kind), s.rng.choice(ROLES[kind.value])
    goal = {
        C.SCOUTING: Goal(kind=G.EXPLORE, amount=40),
        C.BUILDING: Goal(kind=G.BUILD, amount=20),
        C.COMBAT: Goal(kind=G.DEFEND, amount=30),
        C.STRATEGY: Goal(kind=G.LEAD, amount=3),
        C.DIPLOMACY: Goal(kind=G.DIPLOMACY, amount=1),
    }[best]
    return goal, s.rng.choice(ROLES[best])


def organize(s: Situation, staffing: StaffingPlan) -> list[Impulse]:
    """Form, grow, leave or break up teams."""
    obs, me, p = s.obs, s.me, s.traits
    acts: list[Impulse] = []
    drive = 0.55 * p.ambition + 0.45 * me.skill(C.STRATEGY) + 0.2 * p.sociability

    if obs.team is None and not obs.invites:
        known = [a for a in obs.agents if a.trust > 0.02 and a.team_id is None]
        if known and drive > 0.5 and _pulse(s, 3, "team") and staffing.action is None:
            kind = max(s.urgency, key=lambda k: (s.urgency[k], k))
            goal = Goal(kind=G.GATHER, amount=60, resource=kind)
            crew = s.rng.choice(CREWS[max(me.skills, key=lambda c: (me.skills[c], c))])
            acts.append(Impulse(65, CreateTeam(name=f"{me.name}'s {crew}", objective_title=describe(goal),
                                               objective=goal, invite=[a.id for a in known[:4]])))
        return acts

    team = obs.team
    if team is None:
        return acts
    room = obs.spawning.max_team_size - len(team.members)
    if obs.leads_team:
        if room > 0 and p.sociability > 0.3 and _pulse(s, 4, "invite"):
            guest = next((a for a in sorted(obs.agents, key=lambda a: (-a.trust, a.id))
                          if a.org_id != obs.org_id and a.trust > 0.05 and a.pos), None)
            if guest:
                acts.append(Impulse(45, InviteAgent(agent_id=guest.id)))
        if team.objective is None:
            kind = max(s.urgency, key=lambda k: (s.urgency[k], k))
            goal = Goal(kind=G.GATHER, amount=float(max(30, min(90, round(s.deficits[kind] or 40)))), resource=kind)
            if obs.org_level < obs.stage.level and s.home and s.rng.random() < 0.35:
                goal = Goal(kind=G.BUILD, amount=float(max(10, round(s.home.work_left))))
            acts.append(Impulse(50, SetTeamObjective(title=describe(goal), goal=goal)))
        if team.parent_team and obs.social.allow_secession:
            chief = _parent_leader(s)
            grievance = -me.memory.trust.get(chief, 0) if chief else 0
            if len(team.members) >= 3 and grievance + 0.5 * p.ambition - 0.6 * p.loyalty > 0.3 and _pulse(s, 5, "secede"):
                acts.append(Impulse(72, Secede(reason="we are better off on our own")))
        if not team.parent_team and team.age > 15 and len(team.members) >= 2 and team.rate < 0.3 and not s.home:
            acts.append(Impulse(40, DissolveTeam(reason="it is going nowhere")))
    else:
        trust = me.memory.trust.get(team.leader, 0)
        if trust < -0.25 - 0.5 * p.loyalty + 0.2 * p.ambition and _pulse(s, 4, "leave"):
            acts.append(Impulse(66, LeaveTeam(reason="I no longer trust how this is run")))
    return acts


def _parent_leader(s: Situation) -> str | None:
    """The person my sub-team answers to: my creator if we share an organization, else nobody known."""
    mates = {a.id: a for a in s.obs.agents if a.org_id == s.obs.org_id}
    return s.me.parent_id if s.me.parent_id in mates else None


# --- telling --------------------------------------------------------------------------------


def speak(s: Situation) -> list[Impulse]:
    obs, me, p = s.obs, s.me, s.traits
    acts: list[Impulse] = []
    news = [n for n in obs.nodes if n.visible and n.amount > 8 and me.memory.nodes[n.id].source is None]
    period = 9 - round(5 * p.sociability)
    if news and _pulse(s, max(3, period), "intel"):
        best = max(news, key=lambda n: (s.urgency.get(n.kind, 0), n.amount, n.id))
        text = f"There is {best.kind.value} at {best.pos[0]},{best.pos[1]}, about {best.amount:.0f} left."
        if obs.team and len(obs.team.members) + len(obs.team.sub_teams) > 1:
            acts.append(Impulse(48, Say(channel="team", kind="intel", text=text)))
        elif me.parent_id and any(a.id == me.parent_id for a in obs.agents):
            acts.append(Impulse(44, Say(channel="direct", to=me.parent_id, kind="intel", text=text)))
        elif p.generosity > 0.5 and _pulse(s, 9, "share"):
            acts.append(Impulse(30, Say(channel="broadcast", kind="intel", text=text)))
    if s.vigor < 0.25 and s.held(R.FOOD) < 1 and obs.team and _pulse(s, 3, "help"):
        acts.append(Impulse(58, Say(channel="team", kind="request", text="I am running out of food out here.")))
    if obs.threats and s.home and _pulse(s, 4, "alarm") and obs.team:
        foe = obs.threats[0]
        acts.append(Impulse(52, Say(channel="team", kind="request",
                                    text=f"The {foe.name} are at {foe.pos[0]},{foe.pos[1]}. We need defenders.")))
    return acts


# --- between organizations ---------------------------------------------------------------------


def diplomacy(s: Situation) -> list[Impulse]:
    obs, p = s.obs, s.traits
    if not obs.leads_org:
        return []
    acts: list[Impulse] = []
    orgs = {o.id: o for o in obs.orgs}
    own_ready = _readiness(s)
    late = 1 - obs.turns_left / max(1, obs.turns_left + obs.turn)

    for trade in obs.trades:
        partner = orgs.get(trade.from_team)
        stock = obs.org_stock
        gain = sum(v * (0.35 + 1.6 * s.urgency.get(k, 0)) for k, v in trade.give.items())
        pain = sum(v * (0.35 + 1.6 * s.urgency.get(k, 0)) for k, v in trade.want.items())
        able = all(stock.get(k, 0) >= v for k, v in trade.want.items())
        accept = able and gain * (1 + 0.3 * (partner.trust if partner else 0)) > pain * 1.02
        reason = "" if accept else "we need those ourselves" if able else "we do not have it"
        acts.append(Impulse(78, AnswerTrade(trade_id=trade.id, accept=accept, reason=reason)))

    for proposal in obs.alliance_proposals:
        partner = orgs.get(proposal.from_team)
        if not partner:
            continue
        score = 0.12 + 0.9 * partner.trust + 0.3 * p.sociability + 0.55 * partner.readiness + 0.4 * late
        score -= 0.45 * p.ambition + 0.5 * max(0, own_ready - partner.readiness)
        fits = obs.coalition + partner.coalition <= obs.social.max_alliance_orgs
        accept = fits and score > 0.42
        reason = "" if accept else "the alliance is as large as it may be" if not fits else "we are doing well alone" if own_ready > partner.readiness else "we are not ready for that"
        acts.append(Impulse(77, AnswerAlliance(proposal_id=proposal.id, accept=accept, reason=reason)))

    others = sorted((o for o in obs.orgs if not o.allied), key=lambda o: (-o.trust, o.id))
    if obs.orgs and s.home and obs.social.allow_trade and _pulse(s, 5, "trade"):
        surplus = {k: obs.org_stock.get(k, 0) - v for k, v in s.targets.items()}
        for kind in R:
            surplus.setdefault(kind, obs.org_stock.get(kind, 0))
        spare = max(surplus, key=lambda k: (surplus[k], k))
        short = max(s.deficits, key=lambda k: (s.deficits[k], k))
        partners = [o for o in obs.orgs if o.level > 0 and o.trust > -0.35]
        partner = max(partners, key=lambda o: (o.allied, o.trust, o.id), default=None)
        if partner and spare != short and surplus[spare] >= 8 and s.deficits[short] >= 5:
            give = float(min(24, round(surplus[spare] * 0.7)))
            scarce = {R.CRYSTAL: 0.4, R.ORE: 0.7}.get(short, 0.9)
            want = float(max(2, min(round(s.deficits[short]), round(give * scarce))))
            acts.append(Impulse(42, ProposeTrade(to_team=partner.id, give={spare: give}, want={short: want})))
    if others and obs.social.allow_alliances and _pulse(s, 7, "ally"):
        fitting = [o for o in others if obs.coalition + o.coalition <= obs.social.max_alliance_orgs]
        partner = max(fitting, key=lambda o: (o.trust + 0.6 * o.readiness, o.id), default=None)
        need = 0 if partner is None else 0.3 * p.sociability + 0.5 * late + 0.5 * (1 - own_ready) - 0.4 * p.ambition + 0.6 * partner.trust
        if partner and need > 0.3:
            acts.append(Impulse(41, ProposeAlliance(to_team=partner.id, pitch="Together we can reach the goal.")))
    for ally, alliance_id in obs.alliance_ids.items():
        partner = orgs.get(ally)
        if partner and partner.trust < -0.35 and _pulse(s, 6, "break"):
            acts.append(Impulse(43, BreakAlliance(alliance_id=alliance_id, reason="they broke our trust")))
    return acts


def _readiness(s: Situation) -> float:
    urgency = [s.urgency[k] for k in s.obs.stage.stock] or [0]
    level = min(1.0, s.obs.org_level / s.obs.stage.level) if s.obs.stage.level else 1
    return (sum(1 - u for u in urgency) + level) / (len(urgency) + 1)


def impulses(s: Situation, staffing: StaffingPlan, keep: Stock, spawning: bool) -> list[MinorAction]:
    """Everything worth saying or agreeing to this turn, most pressing first."""
    acts = upkeep(s, keep, spawning)
    if spawning and staffing.withdraw:
        acts.append(Impulse(101, staffing.withdraw))
    invites = answer_invites(s)
    acts += answer_offers(s) + invites + review(s) + speak(s) + diplomacy(s)
    if not spawning:
        acts += delegate(s, staffing)
    if not any(isinstance(i.action, AnswerInvite) and i.action.accept for i in invites):
        acts += organize(s, staffing)
    acts.sort(key=lambda i: -i.urgency)
    return [i.action for i in acts][: s.obs.social.minor_actions_per_turn]
