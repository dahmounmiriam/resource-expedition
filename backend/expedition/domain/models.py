"""Game state. Plain typed data: no IO, no reasoning, no rules enforcement."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .enums import (
    TERMINAL_STATES,
    AgentState,
    Capability,
    EventType,
    GameStatus,
    GoalKind,
    Outcome,
    Resource,
    TaskStatus,
    Tool,
)
from .rules import Rules, StageRule

Pos = tuple[int, int]
Stock = dict[Resource, float]


def distance(a: Pos, b: Pos) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def total(stock: Stock) -> float:
    return sum(stock.values())


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- agents ---------------------------------------------------------------


class Personality(Model):
    ambition: float = Field(0.5, ge=0, le=1)
    sociability: float = Field(0.5, ge=0, le=1)
    loyalty: float = Field(0.5, ge=0, le=1)
    caution: float = Field(0.5, ge=0, le=1)
    curiosity: float = Field(0.5, ge=0, le=1)
    generosity: float = Field(0.5, ge=0, le=1)


class Goal(Model):
    """What 'done' means, measured by the engine rather than claimed by the agent."""

    kind: GoalKind
    amount: float = Field(1, gt=0)
    resource: Resource | None = None
    region: Pos | None = None
    target_id: str | None = None


class Objective(Model):
    id: str
    title: str
    goal: Goal
    progress: float = 0
    priority: float = Field(0.5, ge=0, le=1)
    origin: str = "self"  # founding | creator | self | leader
    status: str = "open"  # open | done | dropped
    created_turn: int = 0


class Episode(Model):
    turn: int
    kind: str
    text: str
    salience: float = 0.3


class NodeBelief(Model):
    """What an agent thinks it knows. Can be stale, and can come from others."""

    id: str
    kind: Resource
    pos: Pos
    amount: float
    seen_turn: int
    source: str | None = None


class PlaceBelief(Model):
    id: str
    pos: Pos
    seen_turn: int


class Lessons(Model):
    """Experience that changes future choices."""

    delegation: float = Field(1.0, description="Confidence that creating agents pays off")
    spawns: int = 0
    spawn_successes: int = 0


class Memory(Model):
    episodes: list[Episode] = Field(default_factory=list)
    nodes: dict[str, NodeBelief] = Field(default_factory=dict)
    sites: dict[str, PlaceBelief] = Field(default_factory=dict)
    settlements: dict[str, PlaceBelief] = Field(default_factory=dict)
    trust: dict[str, float] = Field(default_factory=dict)
    known_map: str = "0"  # hex bitmask of surveyed tiles
    lessons: Lessons = Field(default_factory=Lessons)


class Metrics(Model):
    score: float = 0
    explored: int = 0
    gathered: dict[Resource, float] = Field(default_factory=dict)
    deposited: float = 0
    built: float = 0
    fought: float = 0
    site_work: float = 0
    tasks_completed: int = 0
    tasks_failed: int = 0
    tasks_rejected: int = 0
    agents_created: int = 0
    messages_sent: int = 0
    agreements: int = 0
    invalid_actions: int = 0
    idle_turns: int = 0
    recent_scores: list[float] = Field(default_factory=list)


class Agent(Model):
    id: str
    name: str
    role: str
    generation: int = 0
    parent_id: str | None = None
    children: list[str] = Field(default_factory=list)
    created_turn: int = 0
    ended_turn: int | None = None
    end_reason: str | None = None
    state: AgentState = AgentState.CREATED
    state_log: list[tuple[int, AgentState]] = Field(default_factory=list)

    personality: Personality = Field(default_factory=Personality)
    skills: dict[Capability, float] = Field(default_factory=dict)
    tools: list[Tool] = Field(default_factory=list)
    objectives: list[Objective] = Field(default_factory=list)
    memory: Memory = Field(default_factory=Memory)

    pos: Pos = (0, 0)
    energy: float = 100
    starving: int = 0
    inventory: Stock = Field(default_factory=dict)
    team_id: str | None = None
    last_spawn_turn: int | None = None
    inbox: list[Message] = Field(default_factory=list)

    metrics: Metrics = Field(default_factory=Metrics)
    thought: str = ""
    last_action: str = ""
    intent: str = ""  # what it set out to do, so a plan can span turns
    mind: str = "mock"

    @property
    def alive(self) -> bool:
        return self.state not in TERMINAL_STATES

    def skill(self, capability: Capability) -> float:
        return self.skills.get(capability, 0.05)

    def carrying(self) -> float:
        return total(self.inventory)


# --- social ---------------------------------------------------------------


class Message(Model):
    id: str
    turn: int
    sender: str
    channel: str  # direct | team | broadcast
    to: str | None = None
    kind: str = "chat"  # chat | intel | report | request | negotiation
    text: str = ""
    intel: list[NodeBelief] = Field(default_factory=list)
    charts: str | None = None


class Task(Model):
    id: str
    title: str
    goal: Goal
    issuer: str
    assignee: str
    team_id: str | None = None
    parent_task: str | None = None
    objective_id: str | None = None  # the issuer's objective this work serves
    reward: Stock = Field(default_factory=dict)
    escrow: Stock = Field(default_factory=dict)
    status: TaskStatus = TaskStatus.OFFERED
    progress: float = 0
    created_turn: int = 0
    deadline: int = 0
    closed_turn: int | None = None
    trail: list[str] = Field(default_factory=list)


class Team(Model):
    id: str
    name: str
    leader: str
    members: list[str] = Field(default_factory=list)
    parent_team: str | None = None
    objective: Objective | None = None
    created_turn: int = 0
    dissolved_turn: int | None = None
    dissolve_reason: str | None = None
    score: float = 0
    recent_scores: list[float] = Field(default_factory=list)
    tasks_completed: int = 0
    tasks_failed: int = 0

    @property
    def active(self) -> bool:
        return self.dissolved_turn is None


class Invite(Model):
    id: str
    team_id: str
    inviter: str
    agent_id: str
    expires: int


class Trade(Model):
    id: str
    from_team: str
    to_team: str
    give: Stock
    want: Stock
    expires: int


class AllianceProposal(Model):
    id: str
    from_team: str
    to_team: str
    expires: int


class Alliance(Model):
    id: str
    teams: tuple[str, str]
    since: int


# --- world ----------------------------------------------------------------


class ResourceNode(Model):
    id: str
    kind: Resource
    pos: Pos
    amount: float
    capacity: float
    regen: float = 0
    richness: float = 1
    found_by: str | None = None


class Site(Model):
    """A challenge one agent can rarely finish alone."""

    id: str
    name: str
    pos: Pos
    capability: Capability
    effort: float
    crew: int = 2
    progress: float = 0
    contributions: dict[str, float] = Field(default_factory=dict)
    reward: Stock = Field(default_factory=dict)
    done_turn: int | None = None
    found_by: str | None = None


class Threat(Model):
    id: str
    name: str
    pos: Pos
    hp: float
    strength: float
    spawned_turn: int = 0


class Settlement(Model):
    id: str
    name: str
    pos: Pos
    team_id: str | None
    founder: str
    level: int = 1
    work: float = 0
    stock: Stock = Field(default_factory=dict)
    founded_turn: int = 0


class Effect(Model):
    """A temporary world condition such as a storm or a drought."""

    id: str
    kind: str
    name: str
    until: int
    magnitude: float = 1


class TurnStats(Model):
    turn: int
    alive: int
    created: int
    ended: int
    teams: int
    organizations: int
    alliances: int
    max_depth: int
    complexity: float
    stock: Stock
    gathered: float
    consumed: float
    tasks_open: int
    tasks_completed: int
    tasks_closed: int
    objectives_completed: int
    objectives_total: int
    messages: int
    team_rate: float | None  # score per agent; None on a turn when nobody was in a team, or nobody was alone
    solo_rate: float | None
    objective_progress: float
    llm_calls: int = 0
    llm_tokens: int = 0


class GameEvent(Model):
    seq: int
    turn: int
    type: EventType
    text: str
    actor: str | None = None
    target: str | None = None
    team: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class GameState(Model):
    id: str
    name: str
    seed: int
    rules: Rules
    turn: int = 0
    status: GameStatus = GameStatus.READY
    outcome: Outcome | None = None
    winners: list[str] = Field(default_factory=list)
    stage: int = 0
    demand: dict[Resource, float] = Field(default_factory=dict, description="Event-driven change to the current stage goal")

    terrain: list[str] = Field(default_factory=list)
    nodes: dict[str, ResourceNode] = Field(default_factory=dict)
    sites: dict[str, Site] = Field(default_factory=dict)
    threats: dict[str, Threat] = Field(default_factory=dict)
    settlements: dict[str, Settlement] = Field(default_factory=dict)
    effects: list[Effect] = Field(default_factory=list)

    agents: dict[str, Agent] = Field(default_factory=dict)
    teams: dict[str, Team] = Field(default_factory=dict)
    tasks: dict[str, Task] = Field(default_factory=dict)
    invites: dict[str, Invite] = Field(default_factory=dict)
    trades: dict[str, Trade] = Field(default_factory=dict)
    proposals: dict[str, AllianceProposal] = Field(default_factory=dict)
    alliances: dict[str, Alliance] = Field(default_factory=dict)

    counters: dict[str, int] = Field(default_factory=dict)
    history: list[TurnStats] = Field(default_factory=list)
    llm_calls: int = 0
    llm_tokens: int = 0

    # --- read helpers -----------------------------------------------------

    def next_id(self, prefix: str) -> str:
        self.counters[prefix] = self.counters.get(prefix, 0) + 1
        return f"{prefix}{self.counters[prefix]}"

    def current_stage(self) -> StageRule:
        """The goal in force now: the configured stage, adjusted by what the world has thrown at us."""
        stage = self.rules.stages[min(self.stage, len(self.rules.stages) - 1)]
        stock = {k: float(round(v * self.demand.get(k, 1))) for k, v in stage.stock.items()}
        return stage.model_copy(update={"stock": stock})

    def living(self) -> list[Agent]:
        return [a for a in self.agents.values() if a.alive]

    def org_of_team(self, team_id: str | None) -> str | None:
        """Root of the team tree. An organization is identified by its root team."""
        seen: set[str] = set()
        while team_id and team_id in self.teams and team_id not in seen:
            seen.add(team_id)
            parent = self.teams[team_id].parent_team
            if not parent or not self.teams[parent].active:
                return team_id
            team_id = parent
        return team_id

    def org_of(self, agent: Agent) -> str | None:
        return self.org_of_team(agent.team_id)

    def org_members(self, org_id: str) -> list[Agent]:
        return [a for a in self.living() if a.team_id and self.org_of_team(a.team_id) == org_id]

    def organizations(self) -> list[Team]:
        return [t for t in self.teams.values() if t.active and self.org_of_team(t.id) == t.id]

    def org_settlements(self, org_id: str | None) -> list[Settlement]:
        if org_id is None:
            return []
        return [s for s in self.settlements.values() if s.team_id == org_id]

    def allies(self, org_id: str | None) -> set[str]:
        """Every organization reachable through active alliances, excluding itself."""
        if org_id is None:
            return set()
        seen, queue = {org_id}, [org_id]
        while queue:
            current = queue.pop()
            for alliance in self.alliances.values():
                if current in alliance.teams:
                    other = alliance.teams[0] if alliance.teams[1] == current else alliance.teams[1]
                    if other not in seen:
                        seen.add(other)
                        queue.append(other)
        return seen - {org_id}

    def terrain_at(self, pos: Pos) -> str:
        return self.terrain[pos[1]][pos[0]]

    def inside(self, pos: Pos) -> bool:
        return 0 <= pos[0] < self.rules.world.width and 0 <= pos[1] < self.rules.world.height


Agent.model_rebuild()
