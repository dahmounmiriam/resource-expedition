from enum import StrEnum


class Resource(StrEnum):
    FOOD = "food"
    WOOD = "wood"
    ORE = "ore"
    CRYSTAL = "crystal"


class Capability(StrEnum):
    SCOUTING = "scouting"
    GATHERING = "gathering"
    BUILDING = "building"
    COMBAT = "combat"
    STRATEGY = "strategy"
    DIPLOMACY = "diplomacy"


class Tool(StrEnum):
    """Tools are hard capability gates, not bonuses: no pickaxe, no ore."""

    PICKAXE = "pickaxe"  # required to mine ore and crystal
    AXE = "axe"  # required to fell wood at full rate
    TOOLKIT = "toolkit"  # required to construct settlement levels
    SPEAR = "spear"  # doubles combat strength
    COMPASS = "compass"  # sees and moves further
    SATCHEL = "satchel"  # carries more
    SEAL = "seal"  # signs trades and alliances on better terms


class Terrain(StrEnum):
    PLAINS = "."
    FOREST = "f"
    MOUNTAIN = "m"
    WATER = "~"


class AgentState(StrEnum):
    CREATED = "created"
    ACTIVE = "active"
    PLANNING = "planning"
    EXECUTING = "executing"
    EVALUATING = "evaluating"
    COMPLETED = "completed"
    TERMINATED = "terminated"
    FAILED = "failed"


TERMINAL_STATES = frozenset({AgentState.COMPLETED, AgentState.TERMINATED, AgentState.FAILED})


class GoalKind(StrEnum):
    """Shared vocabulary for individual objectives, delegated tasks and team objectives."""

    EXPLORE = "explore"
    GATHER = "gather"
    BUILD = "build"
    DEFEND = "defend"
    SITE = "site"
    LEAD = "lead"
    DIPLOMACY = "diplomacy"


class TaskStatus(StrEnum):
    OFFERED = "offered"
    COUNTERED = "countered"
    ACTIVE = "active"
    REJECTED = "rejected"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


OPEN_TASK_STATES = frozenset({TaskStatus.OFFERED, TaskStatus.COUNTERED, TaskStatus.ACTIVE})


class GameStatus(StrEnum):
    READY = "ready"
    RUNNING = "running"
    PAUSED = "paused"
    FINISHED = "finished"


class Outcome(StrEnum):
    VICTORY = "victory"
    COLLAPSE = "collapse"
    TIMEOUT = "timeout"


class EventType(StrEnum):
    # world
    TURN = "turn"
    WORLD_EVENT = "world_event"
    THREAT = "threat"
    DISCOVERY = "discovery"
    SITE = "site"
    STAGE = "stage"
    GAME_OVER = "game_over"
    # agents
    AGENT_CREATED = "agent_created"
    AGENT_ENDED = "agent_ended"
    SPAWN_DECISION = "spawn_decision"
    SPAWN_REFUSED = "spawn_refused"
    DECISION = "decision"
    ACTION = "action"
    ACTION_REJECTED = "action_rejected"
    CONFLICT = "conflict"
    OBJECTIVE = "objective"
    REVIEW = "review"
    # social
    MESSAGE = "message"
    TASK = "task"
    NEGOTIATION = "negotiation"
    TEAM = "team"
    ALLIANCE = "alliance"
    TRADE = "trade"
    RESOURCE = "resource"
    RAID = "raid"
    # operations
    LLM = "llm"
    OPERATOR = "operator"
