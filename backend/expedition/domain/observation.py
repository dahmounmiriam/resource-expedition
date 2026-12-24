"""The contract between the engine and an agent's mind.

A mind receives an Observation (a private copy of what the agent can perceive or
remember) and returns a Decision. It never sees the GameState.
"""

from __future__ import annotations

from pydantic import Field

from .enums import Capability, Resource, Tool
from .models import (
    Agent,
    AllianceProposal,
    Goal,
    Message,
    Model,
    Pos,
    Stock,
    Task,
    Trade,
)
from .rules import EconomyRules, SocialRules, SpawnRules, StageRule, TerminationRules


class AgentView(Model):
    """What others can see of an agent."""

    id: str
    name: str
    role: str
    generation: int
    team_id: str | None
    org_id: str | None
    skills: dict[Capability, float]
    tools: list[Tool]
    pos: Pos | None = None  # only when visible or on the same team
    energy: float | None = None  # only for team-mates and own children
    open_tasks: int = 0
    trust: float = 0


class Subordinate(AgentView):
    """Extra detail for agents I created or lead."""

    is_child: bool = False
    is_member: bool = False
    age: int = 0
    score: float = 0
    rate: float = 0  # score per turn over the recent window
    tasks_completed: int = 0
    tasks_failed: int = 0
    tasks_rejected: int = 0
    idle_turns: int = 0


class NodeView(Model):
    id: str
    kind: Resource
    pos: Pos
    amount: float
    distance: int
    visible: bool
    seen_turn: int
    workers: int = 0


class SiteView(Model):
    id: str
    name: str
    pos: Pos
    capability: Capability
    remaining: float
    crew: int
    distance: int
    present: int = 0


class ThreatView(Model):
    id: str
    name: str
    pos: Pos
    hp: float
    strength: float
    distance: int


class SettlementView(Model):
    id: str
    name: str
    pos: Pos
    org_id: str | None
    mine: bool
    allied: bool
    level: int
    distance: int
    stock: Stock | None = None  # visible to its own organization and allies
    next_cost: Stock | None = None
    work_left: float = 0
    under_way: bool = Field(False, description="Materials for the next level are already spent")
    guards: int = 0


class TeamView(Model):
    id: str
    name: str
    leader: str
    members: list[str]
    parent_team: str | None
    sub_teams: list[str]
    objective_title: str | None = None
    objective: Goal | None = None
    objective_progress: float = 0
    rate: float = 0
    age: int = 0


class OrgView(Model):
    id: str
    name: str
    leader: str
    leader_name: str
    size: int
    level: int
    allied: bool
    coalition: int = Field(1, description="Organizations in its alliance, itself included")
    trust: float
    readiness: float = Field(description="Publicly visible estimate of stage progress, 0 to 1")


class InviteView(Model):
    id: str
    team_id: str
    team_name: str
    inviter: str
    leader: str
    size: int
    has_settlement: bool
    trust: float


class SpawnLimits(Model):
    """Why and how far this agent may create others right now."""

    allowed: bool
    blocked_by: str | None = None
    slots: int = 0
    unit_cost: Stock = Field(default_factory=dict)
    energy_cost: float = 0
    depth_left: int = 0


class Observation(Model):
    turn: int
    turns_left: int
    seed: int
    me: Agent
    org_id: str | None = None
    leads_team: bool = False
    leads_org: bool = False

    economy: EconomyRules
    spawning: SpawnRules
    social: SocialRules
    termination: TerminationRules
    limits: SpawnLimits
    speed: int = 2
    capacity: float = 20

    stage_index: int = 0
    stage: StageRule
    org_stock: Stock = Field(default_factory=dict)
    org_level: int = 0
    org_size: int = 1
    coalition_stock: Stock = Field(default_factory=dict)
    coalition: int = 1

    agents: list[AgentView] = Field(default_factory=list)
    subordinates: list[Subordinate] = Field(default_factory=list)
    team: TeamView | None = None
    orgs: list[OrgView] = Field(default_factory=list)
    nodes: list[NodeView] = Field(default_factory=list)
    sites: list[SiteView] = Field(default_factory=list)
    threats: list[ThreatView] = Field(default_factory=list)
    settlements: list[SettlementView] = Field(default_factory=list)
    frontier: list[Pos] = Field(default_factory=list)
    explored_fraction: float = 0
    conditions: list[str] = Field(default_factory=list)

    inbox: list[Message] = Field(default_factory=list)
    my_tasks: list[Task] = Field(default_factory=list)
    issued_tasks: list[Task] = Field(default_factory=list)
    invites: list[InviteView] = Field(default_factory=list)
    trades: list[Trade] = Field(default_factory=list)
    alliance_proposals: list[AllianceProposal] = Field(default_factory=list)
    alliance_ids: dict[str, str] = Field(default_factory=dict, description="ally org -> alliance id")


class Experience(Model):
    """Something that happened to an agent, delivered for it to interpret."""

    kind: str
    text: str
    other: str | None = None
    value: float = 0


class Outcome(Model):
    turn: int
    action: str
    ok: bool
    detail: str
    rejections: list[str] = Field(default_factory=list)
    experiences: list[Experience] = Field(default_factory=list)
    score_gain: float = 0


class Reflection(Model):
    trust: dict[str, float] = Field(default_factory=dict, description="Changes, not totals")
    delegation: float = 0
    episodes: list[tuple[str, str, float]] = Field(default_factory=list)
