"""Per-turn working context shared by the engine's systems."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Any

from ..domain.enums import EventType, Resource
from ..domain.models import Agent, GameEvent, GameState, Stock, Team
from ..domain.observation import Experience


def rng_for(seed: int, turn: int, purpose: str) -> random.Random:
    """Independent streams, so results do not depend on the order agents finish thinking."""
    return random.Random(f"{seed}/{turn}/{purpose}")


def can_afford(stock: Stock, cost: Stock) -> bool:
    return all(stock.get(k, 0) + 1e-6 >= v for k, v in cost.items())


def take(stock: Stock, cost: Stock) -> None:
    for kind, amount in cost.items():
        left = round(stock.get(kind, 0) - amount, 3)
        if left < -1e-3:
            raise ValueError(f"not enough {kind}: short by {-left}")
        if left <= 1e-3:
            stock.pop(kind, None)
        else:
            stock[kind] = left


def put(stock: Stock, items: Stock) -> None:
    for kind, amount in items.items():
        if amount > 0:
            stock[kind] = round(stock.get(kind, 0) + amount, 3)


def floor1(amount: float) -> float:
    """Round down to a tenth, so a share never exceeds what it was taken from."""
    return math.floor(amount * 10 + 1e-9) / 10


def fmt(stock: Stock) -> str:
    parts = [f"{round(v, 1) or round(v, 2):g} {Resource(k).value}" for k, v in stock.items() if v > 0]
    return ", ".join(parts) or "nothing"


class TurnContext:
    def __init__(self, state: GameState) -> None:
        self.state = state
        self.rules = state.rules
        self.events: list[GameEvent] = []
        self.experiences: dict[str, list[Experience]] = defaultdict(list)
        self.scores: dict[str, float] = defaultdict(float)
        self.withdrawn: dict[str, float] = defaultdict(float)
        self.guards: dict[str, list[str]] = defaultdict(list)
        self.spawns = 0
        self.created = 0
        self.ended = 0
        self.gathered = 0.0
        self.consumed = 0.0
        self.messages = 0

    def rng(self, purpose: str) -> random.Random:
        return rng_for(self.state.seed, self.state.turn, purpose)

    def emit(
        self,
        type_: EventType,
        text: str,
        actor: str | None = None,
        target: str | None = None,
        team: str | None = None,
        **data: Any,
    ) -> GameEvent:
        self.state.counters["event"] = self.state.counters.get("event", 0) + 1
        event = GameEvent(
            seq=self.state.counters["event"],
            turn=self.state.turn,
            type=type_,
            text=text,
            actor=actor,
            target=target,
            team=team,
            data=data,
        )
        self.events.append(event)
        return event

    def feel(self, agent_id: str, kind: str, text: str, other: str | None = None, value: float = 0) -> None:
        """Hand an agent something to interpret when it reflects."""
        self.experiences[agent_id].append(Experience(kind=kind, text=text, other=other, value=value))

    def score(self, agent: Agent, amount: float, *, share: bool = True) -> None:
        if amount <= 0:
            return
        agent.metrics.score = round(agent.metrics.score + amount, 3)
        self.scores[agent.id] += amount
        team = self.state.teams.get(agent.team_id or "")
        seen: set[str] = set()
        while team and team.active and team.id not in seen:
            seen.add(team.id)
            team.score = round(team.score + amount, 3)
            self.scores[team.id] += amount
            team = self.state.teams.get(team.parent_team or "")
        creator = self.state.agents.get(agent.parent_id or "")
        if share and creator and creator.alive:
            self.score(creator, amount * self.rules.scoring.mentor_share, share=False)

    def name(self, agent_id: str | None) -> str:
        agent = self.state.agents.get(agent_id or "")
        return agent.name if agent else "someone"

    def team_name(self, team_id: str | None) -> str:
        team: Team | None = self.state.teams.get(team_id or "")
        return team.name if team else "no team"
