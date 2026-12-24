"""Configurable game rules. Everything tunable about a game lives here."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import Capability, Resource, Tool


class _Rules(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class WorldRules(_Rules):
    width: int = Field(26, ge=12, le=48)
    height: int = Field(16, ge=10, le=32)
    food_nodes: int = Field(11, ge=1, le=60)
    wood_nodes: int = Field(10, ge=1, le=60)
    ore_nodes: int = Field(8, ge=1, le=60)
    crystal_nodes: int = Field(5, ge=1, le=40)
    sites: int = Field(4, ge=0, le=20, description="Ancient sites that need several agents")
    base_vision: int = Field(2, ge=1, le=6)


class SpawnRules(_Rules):
    """Constraints that keep recursive creation bounded."""

    max_depth: int = Field(5, ge=0, le=12, description="Maximum generation of an agent")
    max_agents: int = Field(36, ge=1, le=120, description="Maximum agents alive at once")
    max_total_created: int = Field(110, ge=1, le=500, description="Lifetime cap for one game")
    max_team_size: int = Field(6, ge=2, le=20)
    max_children_per_agent: int = Field(4, ge=0, le=12, description="Living children per agent")
    max_spawns_per_turn: int = Field(4, ge=0, le=20, description="Across the whole game")
    cooldown_turns: int = Field(4, ge=0, le=50)
    cost_food: float = Field(6, ge=0)
    cost_wood: float = Field(4, ge=0)
    energy_cost: float = Field(15, ge=0, le=90)
    cost_growth_per_agent: float = Field(0.02, ge=0, le=1, description="Per living agent")
    cost_growth_per_depth: float = Field(0.12, ge=0, le=2, description="Per generation")
    starting_energy: float = Field(75, ge=10, le=100)
    skill_budget: float = Field(2.3, ge=0.5, le=6, description="Sum of a new agent's skills")
    max_tools: int = Field(3, ge=1, le=7)


class TerminationRules(_Rules):
    starvation_turns: int = Field(4, ge=1, le=30, description="Turns at zero energy before failing")
    release_policy: Literal["independent", "terminate"] = Field(
        "independent", description="What happens to an agent its team releases"
    )
    max_age: int | None = Field(None, ge=5, description="Turns an agent may live, if limited")
    max_idle_turns: int = Field(25, ge=3, description="Idle independents are terminated after this")


class EconomyRules(_Rules):
    max_energy: float = Field(100, ge=20)
    upkeep: float = Field(1.6, ge=0, le=20, description="Energy each agent burns per turn")
    food_energy: float = Field(13, ge=1, description="Energy restored by one food")
    rest_energy: float = Field(7, ge=0)
    carry_capacity: float = Field(20, ge=5)
    base_yield: float = Field(1.0, ge=0.1)
    skill_yield: float = Field(3.2, ge=0)
    node_slots: int = Field(2, ge=1, le=10, description="Agents that can work a node per turn")
    withdraw_allowance: float = Field(16, ge=0, description="Per member per turn")
    trade_loss: float = Field(0.05, ge=0, le=0.9)
    settlement_wood: float = Field(8, ge=0, description="Wood needed to found a settlement")


class SocialRules(_Rules):
    allow_alliances: bool = True
    max_alliance_orgs: int = Field(3, ge=2, le=10)
    allow_raids: bool = True
    allow_secession: bool = True
    allow_trade: bool = True
    minor_actions_per_turn: int = Field(5, ge=1, le=12)
    offer_expiry_turns: int = Field(3, ge=1, le=20)


class EventRules(_Rules):
    event_chance: float = Field(0.09, ge=0, le=1, description="Chance of an unexpected event per turn")
    threat_chance: float = Field(0.06, ge=0, le=1)
    threat_growth: float = Field(0.5, ge=0, le=3, description="Threat strength added per stage")
    max_threats: int = Field(4, ge=0, le=20)
    grace_turns: int = Field(8, ge=0, le=100, description="Quiet turns at the start")


class StageRule(_Rules):
    name: str
    description: str = ""
    level: int = Field(1, ge=0, le=6)
    stock: dict[Resource, float] = Field(default_factory=dict)


class ScoringRules(_Rules):
    explore: float = 0.4
    gather: float = 0.25
    deposit: float = 0.5
    build: float = 1.2
    combat: float = 0.8
    site: float = 0.9
    task_completed: float = 6
    agreement: float = 4
    mentor_share: float = Field(0.08, ge=0, le=0.5, description="Of a child's gains, to its creator")
    stage_bonus: float = 30
    victory_bonus: float = 120


class FounderSpec(_Rules):
    name: str
    role: str
    skills: dict[Capability, float]
    tools: list[Tool]
    leaning: dict[str, float] = Field(
        default_factory=dict, description="Personality centre points, jittered by the seed"
    )


class MindRules(_Rules):
    """Which reasoning engine drives the agents, and what it may spend."""

    provider: Literal["mock", "anthropic", "openai", "ollama"] = "mock"
    model: str | None = Field(None, description="Provider default when empty")
    llm_agents_per_turn: int = Field(4, ge=0, le=100, description="Others use the built-in reasoner")
    max_calls: int = Field(300, ge=0, description="Per game")
    max_tokens_total: int = Field(600_000, ge=0, description="Per game, input plus output")
    max_output_tokens: int = Field(8000, ge=256, le=32000)
    timeout_seconds: float = Field(45, ge=1, le=300)
    max_attempts: int = Field(2, ge=1, le=4)
    concurrency: int = Field(4, ge=1, le=32)
    breaker_threshold: int = Field(4, ge=1, description="Consecutive failures before pausing LLM use")
    breaker_cooldown_turns: int = Field(5, ge=1)


def _default_stages() -> list[StageRule]:
    return [
        StageRule(
            name="Foothold",
            description="Found a settlement and stock the first stores.",
            level=1,
            stock={Resource.FOOD: 20, Resource.WOOD: 20},
        ),
        StageRule(
            name="Working village",
            description="Raise the settlement and open the ore seams.",
            level=2,
            stock={Resource.FOOD: 40, Resource.WOOD: 30, Resource.ORE: 30},
        ),
        StageRule(
            name="The Beacon",
            description="Complete the Beacon and hold enough crystal to light it.",
            level=4,
            stock={Resource.FOOD: 60, Resource.ORE: 40, Resource.CRYSTAL: 25},
        ),
    ]


def _default_founders() -> list[FounderSpec]:
    C, T = Capability, Tool
    return [
        FounderSpec(
            name="Sable",
            role="Pathfinder",
            skills={C.SCOUTING: 0.8, C.DIPLOMACY: 0.5, C.GATHERING: 0.4, C.STRATEGY: 0.4, C.COMBAT: 0.2},
            tools=[T.COMPASS, T.SATCHEL],
            leaning={"curiosity": 0.85, "sociability": 0.65, "ambition": 0.5},
        ),
        FounderSpec(
            name="Corvin",
            role="Architect",
            skills={C.BUILDING: 0.8, C.STRATEGY: 0.7, C.GATHERING: 0.4, C.DIPLOMACY: 0.3, C.COMBAT: 0.1},
            tools=[T.TOOLKIT, T.AXE],
            leaning={"ambition": 0.75, "caution": 0.55, "loyalty": 0.6},
        ),
        FounderSpec(
            name="Marrow",
            role="Prospector",
            skills={C.GATHERING: 0.85, C.COMBAT: 0.5, C.SCOUTING: 0.4, C.STRATEGY: 0.35, C.BUILDING: 0.2},
            tools=[T.PICKAXE, T.SPEAR],
            leaning={"ambition": 0.6, "generosity": 0.35, "caution": 0.35},
        ),
    ]


class Rules(_Rules):
    scenario: str = "The Resource Expedition"
    max_turns: int = Field(180, ge=5, le=2000)
    world: WorldRules = Field(default_factory=WorldRules)
    spawning: SpawnRules = Field(default_factory=SpawnRules)
    termination: TerminationRules = Field(default_factory=TerminationRules)
    economy: EconomyRules = Field(default_factory=EconomyRules)
    social: SocialRules = Field(default_factory=SocialRules)
    events: EventRules = Field(default_factory=EventRules)
    scoring: ScoringRules = Field(default_factory=ScoringRules)
    mind: MindRules = Field(default_factory=MindRules)
    stages: list[StageRule] = Field(default_factory=_default_stages, min_length=1)
    founders: list[FounderSpec] = Field(default_factory=_default_founders, min_length=1, max_length=12)

    @model_validator(mode="after")
    def _founders_fit(self) -> Rules:
        if len(self.founders) > self.spawning.max_agents:
            raise ValueError("max_agents is smaller than the number of founders")
        return self


# Sections that may change while a game is running. World shape, founders and
# the reasoning provider only take effect when a game is created.
LIVE_SECTIONS = ("spawning", "termination", "economy", "social", "events", "scoring", "max_turns", "stages")
