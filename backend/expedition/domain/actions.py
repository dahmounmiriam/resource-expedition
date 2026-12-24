"""The only vocabulary agents have for changing the world.

A turn gives an agent one primary action (what its body does) and a few minor
actions (what it says, hands over or agrees to). The engine validates each one.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .enums import Capability, Tool
from .models import Goal, Objective, Personality, Pos, Stock


class _Action(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaskSpec(_Action):
    title: str = Field(max_length=120)
    goal: Goal
    reward: Stock = Field(default_factory=dict)
    duration: int = Field(20, ge=1, le=200)
    parent_task: str | None = None
    objective_id: str | None = None


class AgentBlueprint(_Action):
    """Everything a creator decides about an agent it wants to exist."""

    role: str = Field(min_length=2, max_length=40)
    skills: dict[Capability, float]
    tools: list[Tool] = Field(default_factory=list)
    personality: Personality = Field(default_factory=Personality)
    objective_title: str = Field(max_length=120)
    objective: Goal
    task: TaskSpec | None = None
    endowment: Stock = Field(default_factory=dict)


# --- primary ---------------------------------------------------------------


class Move(_Action):
    type: Literal["move"] = "move"
    target: Pos


class Gather(_Action):
    type: Literal["gather"] = "gather"
    node_id: str


class Rest(_Action):
    type: Literal["rest"] = "rest"


class FoundSettlement(_Action):
    type: Literal["found"] = "found"
    name: str = Field(max_length=40)


class Build(_Action):
    type: Literal["build"] = "build"
    settlement_id: str


class Spawn(_Action):
    type: Literal["spawn"] = "spawn"
    blueprints: list[AgentBlueprint] = Field(min_length=1, max_length=6)
    placement: Literal["my_team", "new_team", "independent"] = "my_team"
    team_name: str | None = Field(None, max_length=60)
    rationale: str = Field("", max_length=600)


class Attack(_Action):
    type: Literal["attack"] = "attack"
    threat_id: str


class Guard(_Action):
    type: Literal["guard"] = "guard"
    settlement_id: str


class WorkSite(_Action):
    type: Literal["work_site"] = "work_site"
    site_id: str


class Raid(_Action):
    type: Literal["raid"] = "raid"
    settlement_id: str


class Retire(_Action):
    """An agent decides its purpose is served and leaves the expedition."""

    type: Literal["retire"] = "retire"
    reason: str = Field("", max_length=200)


PrimaryAction = Annotated[
    Move | Gather | Rest | FoundSettlement | Build | Spawn | Attack | Guard | WorkSite | Raid | Retire,
    Field(discriminator="type"),
]


# --- minor -----------------------------------------------------------------


class Eat(_Action):
    type: Literal["eat"] = "eat"
    amount: float = Field(gt=0)


class Deposit(_Action):
    type: Literal["deposit"] = "deposit"
    settlement_id: str
    items: Stock


class Withdraw(_Action):
    type: Literal["withdraw"] = "withdraw"
    settlement_id: str
    items: Stock


class Give(_Action):
    type: Literal["give"] = "give"
    to: str
    items: Stock


class Say(_Action):
    type: Literal["say"] = "say"
    channel: Literal["direct", "team", "broadcast"]
    to: str | None = None
    kind: Literal["chat", "intel", "report", "request", "negotiation"] = "chat"
    text: str = Field(max_length=300)


class OfferTask(_Action):
    type: Literal["offer_task"] = "offer_task"
    assignee: str
    spec: TaskSpec


class AnswerTask(_Action):
    type: Literal["answer_task"] = "answer_task"
    task_id: str
    answer: Literal["accept", "reject", "counter"]
    counter_reward: Stock = Field(default_factory=dict)
    reason: str = Field("", max_length=200)


class SettleCounter(_Action):
    """The issuer's reply to a counter-offer."""

    type: Literal["settle_counter"] = "settle_counter"
    task_id: str
    accept: bool
    reason: str = Field("", max_length=200)


class CreateTeam(_Action):
    type: Literal["create_team"] = "create_team"
    name: str = Field(max_length=60)
    objective_title: str = Field(max_length=120)
    objective: Goal
    invite: list[str] = Field(default_factory=list, max_length=8)


class InviteAgent(_Action):
    type: Literal["invite"] = "invite"
    agent_id: str


class AnswerInvite(_Action):
    type: Literal["answer_invite"] = "answer_invite"
    invite_id: str
    accept: bool
    reason: str = Field("", max_length=200)


class LeaveTeam(_Action):
    type: Literal["leave_team"] = "leave_team"
    reason: str = Field("", max_length=200)


class Secede(_Action):
    """A sub-team leader takes the whole sub-team out of its organization."""

    type: Literal["secede"] = "secede"
    reason: str = Field("", max_length=200)


class DissolveTeam(_Action):
    type: Literal["dissolve_team"] = "dissolve_team"
    reason: str = Field("", max_length=200)


class SetTeamObjective(_Action):
    type: Literal["set_team_objective"] = "set_team_objective"
    title: str = Field(max_length=120)
    goal: Goal


class ReviewAgent(_Action):
    """A creator or leader judges someone's results: keep, change, or let go."""

    type: Literal["review"] = "review"
    agent_id: str
    verdict: Literal["retain", "modify", "release"]
    rating: float = Field(ge=0, le=1)
    note: str = Field("", max_length=200)
    new_role: str | None = Field(None, max_length=40)
    new_objective_title: str | None = Field(None, max_length=120)
    new_objective: Goal | None = None


class ProposeTrade(_Action):
    type: Literal["propose_trade"] = "propose_trade"
    to_team: str
    give: Stock
    want: Stock


class AnswerTrade(_Action):
    type: Literal["answer_trade"] = "answer_trade"
    trade_id: str
    accept: bool
    reason: str = Field("", max_length=200)


class ProposeAlliance(_Action):
    type: Literal["propose_alliance"] = "propose_alliance"
    to_team: str
    pitch: str = Field("", max_length=200)


class AnswerAlliance(_Action):
    type: Literal["answer_alliance"] = "answer_alliance"
    proposal_id: str
    accept: bool
    reason: str = Field("", max_length=200)


class BreakAlliance(_Action):
    type: Literal["break_alliance"] = "break_alliance"
    alliance_id: str
    reason: str = Field("", max_length=200)


MinorAction = Annotated[
    Eat
    | Deposit
    | Withdraw
    | Give
    | Say
    | OfferTask
    | AnswerTask
    | SettleCounter
    | CreateTeam
    | InviteAgent
    | AnswerInvite
    | LeaveTeam
    | Secede
    | DissolveTeam
    | SetTeamObjective
    | ReviewAgent
    | ProposeTrade
    | AnswerTrade
    | ProposeAlliance
    | AnswerAlliance
    | BreakAlliance,
    Field(discriminator="type"),
]

Action = PrimaryAction | MinorAction


# --- decisions --------------------------------------------------------------


class Option(_Action):
    """One thing the agent weighed, kept so a human can see why it chose."""

    label: str
    score: float


class StaffingAssessment(_Action):
    """The agent's own case for or against creating other agents."""

    demand: dict[Capability, float] = Field(default_factory=dict)
    capacity: dict[Capability, float] = Field(default_factory=dict)
    missing: list[str] = Field(default_factory=list)
    benefit: float = 0
    cost: float = 0
    wanted: int = 0
    verdict: str = ""


class Decision(_Action):
    primary: PrimaryAction = Field(default_factory=Rest)
    minor: list[MinorAction] = Field(default_factory=list)
    thought: str = Field("", max_length=600)
    intent: str = Field("", max_length=120)
    options: list[Option] = Field(default_factory=list)
    staffing: StaffingAssessment | None = None
    new_objectives: list[Objective] = Field(default_factory=list)
    drop_objectives: list[str] = Field(default_factory=list)
    remember: str | None = Field(None, max_length=300)
    source: str = "mock"
