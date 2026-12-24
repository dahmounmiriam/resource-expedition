"""Asking a language model to decide as an agent.

The model gets the same beliefs the built-in reasoner uses and picks from the same
legal options, but it also designs any agents it wants to create and answers offers
in its own words. Its answer is then checked like any other decision.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..domain.actions import (
    AgentBlueprint,
    AnswerAlliance,
    AnswerInvite,
    AnswerTask,
    AnswerTrade,
    Decision,
    Say,
    Spawn,
    TaskSpec,
)
from ..domain.enums import Capability, GoalKind, Resource, TaskStatus, Tool
from ..domain.models import Goal, Personality
from ..domain.observation import Observation
from .options import Choice
from .reasoner import commit
from .situation import CAPABILITY_OF, Situation, tool_needed
from .staffing import StaffingPlan, describe

CREATE = "create agents of your own design"

SYSTEM = """You are one autonomous agent in The Resource Expedition, a turn-based survival world.
You decide only for yourself. You have your own personality, aims and memory. You may cooperate,
compete, refuse requests, or leave a team. You do not have to obey whoever created you.

How the world works:
- Energy falls every turn. Eating food restores it. At zero for a few turns you are gone.
- Resources are food, wood, ore and crystal. Ore and crystal need a pickaxe. Building needs a toolkit.
  A spear helps in fights, a compass helps scouting, a satchel carries more.
- Organizations found settlements, stock them and raise their level to meet the current stage goal.
- Creating agents costs food, wood and energy, and they must eat. It pays when your workload is larger
  than you can handle or needs a skill or tool you lack. Agents you create can create others too.

Pick exactly one numbered option. Keep "thought" to one or two plain sentences in the first person.
Only fill "recruits" when you pick an option that creates agents. Give each recruit a distinct job.
Answer the offers you were sent, using their ids. Leave "say_to" as "nobody" if you have nothing to say."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Recruit(_Strict):
    role: str = Field(description="Short job title")
    main_skill: Capability
    second_skill: Capability
    tools: list[Tool]
    loyalty: float = Field(description="0 to 1")
    ambition: float = Field(description="0 to 1; ambitious agents build their own crews")
    job: Literal["explore", "gather", "build", "defend"]
    resource: Resource | None = Field(description="For gather jobs")
    amount: int = Field(description="Size of the job, usually 15 to 60")


class Answer(_Strict):
    offer_id: str
    accept: bool
    reason: str


class Verdict(_Strict):
    option: int
    thought: str
    recruits: list[Recruit]
    answers: list[Answer]
    say_to: Literal["nobody", "team", "everyone"]
    say: str
    remember: str = Field(description="One thing worth remembering, or empty")


class BadVerdict(ValueError):
    """The model answered, but not with something this agent can do."""


def menu(s: Situation, staffing: StaffingPlan, ranked: list[Choice]) -> list[Choice]:
    """The options on offer. Creating agents is offered whenever it is legal and affordable."""
    options = ranked[:7]
    limits = s.obs.limits
    affordable = all(s.held(k) >= v for k, v in limits.unit_cost.items())
    has_spawn = any(isinstance(c.action, Spawn) for c in options)
    if limits.allowed and affordable and not has_spawn and s.me.energy > limits.energy_cost + 12:
        # The placeholder action is replaced by the model's own design in `apply`.
        options.append(Choice(CREATE, 0, ranked[0].action, ""))
    return options


def brief(s: Situation, staffing: StaffingPlan, options: list[Choice], complaint: str | None) -> str:
    obs, me = s.obs, s.me
    names = {a.id: a.name for a in obs.agents} | {me.id: "me"}
    offers = [
        {"id": t.id, "kind": "task", "from": names.get(t.issuer, t.issuer), "ask": t.title,
         "reward": t.reward, "turns": t.deadline - obs.turn}
        for t in obs.my_tasks if t.status == TaskStatus.OFFERED
    ]
    offers += [{"id": i.id, "kind": "invitation", "team": i.team_name, "size": i.size, "my_trust": i.trust}
               for i in obs.invites]
    offers += [{"id": t.id, "kind": "trade", "they_give": t.give, "they_want": t.want} for t in obs.trades]
    offers += [{"id": p.id, "kind": "alliance", "from": next((o.name for o in obs.orgs if o.id == p.from_team), "?")}
               for p in obs.alliance_proposals]
    facts = {
        "turn": obs.turn,
        "turns_left": obs.turns_left,
        "me": {
            "name": me.name, "role": me.role, "generation": me.generation, "energy": round(me.energy),
            "carrying": me.inventory, "skills": me.skills, "tools": me.tools,
            "personality": me.personality.model_dump(),
            "aims": [f"{o.title} ({o.progress:g}/{o.goal.amount:g})" for o in s.aims],
            "accepted_tasks": [f"{t.title} ({t.progress:g}/{t.goal.amount:g})" for t in s.duties],
            "memories": [e.text for e in sorted(me.memory.episodes, key=lambda e: (-e.salience, -e.turn))[:6]],
        },
        "group": {
            "team": obs.team.name if obs.team else None,
            "i_lead": obs.leads_team,
            "size": obs.org_size,
            "settlement_level": obs.org_level,
            "stores": obs.org_stock,
            "people_i_answer_for": [f"{x.name}, {x.role}, {x.open_tasks} open tasks" for x in obs.subordinates[:8]],
        },
        "stage_goal": {"name": obs.stage.name, "level": obs.stage.level, "stock": obs.stage.stock},
        "still_missing": {k: round(v) for k, v in s.deficits.items() if v > 0},
        "others": [{"org": o.name, "size": o.size, "level": o.level, "allied": o.allied, "my_trust": o.trust}
                   for o in obs.orgs[:5]],
        "dangers": [f"{t.name}, {t.distance} tiles away, strength {t.strength:g}" for t in obs.threats[:3]],
        "conditions": obs.conditions,
        "creating_agents": {
            "possible": obs.limits.allowed, "blocked_by": obs.limits.blocked_by, "slots": obs.limits.slots,
            "cost_each": obs.limits.unit_cost,
            "my_estimate": staffing.assessment.model_dump(include={"demand", "capacity", "missing", "verdict"}),
        },
        "offers": offers,
    }
    lines = [json.dumps(facts, default=str, separators=(",", ":")), "", "Options:"]
    lines += [f"{i}. {c.label}" + (f" - {c.why}" if c.why else "") for i, c in enumerate(options, 1)]
    if complaint:
        lines += ["", f"Your previous answer was not usable: {complaint}. Answer again."]
    return "\n".join(lines)


def blueprint(s: Situation, recruit: Recruit) -> AgentBlueprint:
    """Fit the model's idea inside the skill and tool budgets."""
    rules = s.obs.spawning
    weights = {c: 0.12 for c in Capability}
    weights[recruit.second_skill] = 0.5
    weights[recruit.main_skill] = 0.9
    scale = min(1.0, rules.skill_budget / sum(weights.values()))
    kind = GoalKind(recruit.job)
    resource = (recruit.resource or Resource.FOOD) if kind == GoalKind.GATHER else None
    goal = Goal(kind=kind, amount=float(max(5, min(90, recruit.amount))), resource=resource)
    needed = tool_needed(goal)
    tools = list(dict.fromkeys([*([needed] if needed else []), *recruit.tools]))[: rules.max_tools]

    def unit(value: float) -> float:
        return round(min(1.0, max(0.0, value)), 2)

    return AgentBlueprint(
        role=(recruit.role.strip() or CAPABILITY_OF[kind].value)[:40],
        skills={c: round(max(0, w * scale - 0.005), 2) for c, w in weights.items()},
        tools=tools,
        personality=Personality(loyalty=unit(recruit.loyalty), ambition=unit(recruit.ambition)),
        objective_title=describe(goal),
        objective=goal,
        task=TaskSpec(title=describe(goal), goal=goal, duration=30),
    )


def apply(s: Situation, staffing: StaffingPlan, options: list[Choice], verdict: Verdict, source: str) -> Decision:
    """Turn the model's verdict into a decision, or raise BadVerdict saying what is wrong with it."""
    obs = s.obs
    if not 1 <= verdict.option <= len(options):
        raise BadVerdict(f"option must be between 1 and {len(options)}")
    choice = options[verdict.option - 1]
    creates = choice.label == CREATE or isinstance(choice.action, Spawn)
    if creates and verdict.recruits:
        if len(verdict.recruits) > obs.limits.slots:
            raise BadVerdict(f"at most {obs.limits.slots} recruits are allowed")
        team = obs.team
        room = obs.spawning.max_team_size - (len(team.members) if team else 1)
        mine = team is None or (obs.leads_team and room >= len(verdict.recruits))
        action = Spawn(blueprints=[blueprint(s, r) for r in verdict.recruits],
                       placement="my_team" if mine else "new_team", team_name=f"{s.me.name}'s company",
                       rationale=verdict.thought[:600])
        price = {k: v * len(action.blueprints) for k, v in obs.limits.unit_cost.items()}
        drawn = staffing.withdraw.items if staffing.withdraw else {}
        if any(s.held(k) + drawn.get(k, 0) < v for k, v in price.items()):
            raise BadVerdict(f"you cannot pay for {len(verdict.recruits)} recruits")
        choice = Choice(f"create {', '.join(b.role for b in action.blueprints)}", 0, action, "")
    elif choice.label == CREATE:
        raise BadVerdict("you chose to create agents but described none")

    decision = commit(s, staffing, options, choice)
    decision.thought = verdict.thought.strip()[:600] or decision.thought
    decision.source = source
    decision.remember = verdict.remember.strip()[:300] or None
    for answer in verdict.answers:
        _override(decision, answer, obs)
    if verdict.say_to != "nobody" and verdict.say.strip() and (verdict.say_to != "team" or obs.team):
        channel = "team" if verdict.say_to == "team" else "broadcast"
        decision.minor = [*decision.minor[: obs.social.minor_actions_per_turn - 1],
                          Say(channel=channel, text=verdict.say.strip()[:300])]
    return decision


def _override(decision: Decision, answer: Answer, obs: Observation) -> None:
    """Replace the reasoner's reply to an offer with the model's own."""
    reason = answer.reason.strip()[:200]
    key = answer.offer_id
    for index, action in enumerate(decision.minor):
        match action:
            case AnswerTask(task_id=i) if i == key:
                decision.minor[index] = AnswerTask(task_id=i, answer="accept" if answer.accept else "reject", reason=reason)
            case AnswerInvite(invite_id=i) if i == key:
                decision.minor[index] = AnswerInvite(invite_id=i, accept=answer.accept, reason=reason)
            case AnswerTrade(trade_id=i) if i == key:
                decision.minor[index] = AnswerTrade(trade_id=i, accept=answer.accept, reason=reason)
            case AnswerAlliance(proposal_id=i) if i == key:
                decision.minor[index] = AnswerAlliance(proposal_id=i, accept=answer.accept, reason=reason)
