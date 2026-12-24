"""Running games. One session owns one game's state and is the only thing that advances it."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import time
import uuid
from typing import Any

from pydantic import ValidationError

from ..agents.mind import AgentMind
from ..domain.enums import EventType, GameStatus
from ..domain.models import GameEvent, GameState
from ..domain.rules import LIVE_SECTIONS, Rules
from ..engine.context import TurnContext
from ..engine.engine import Engine, new_game
from ..engine.environment import CATALOG, trigger
from ..infra.bus import Bus
from ..infra.store import Store
from ..llm.providers import DEFAULT_MODELS, create_client
from .views import frame, meta

log = logging.getLogger("expedition.session")

MIN_SPEED, MAX_SPEED = 0.2, 20.0


class Refused(Exception):
    """A request that makes sense but cannot be carried out now."""


def build_engine(state: GameState) -> Engine:
    rules = state.rules.mind
    client = create_client(rules.provider, rules.model, rules.timeout_seconds)
    # Long enough for every consultation to use all its attempts, so the engine's own limit is a last resort.
    rounds = math.ceil(rules.llm_agents_per_turn / rules.concurrency) * rules.max_attempts
    return Engine(AgentMind(rules, client, state.llm_calls, state.llm_tokens), rounds * rules.timeout_seconds + 30)


class GameSession:
    def __init__(self, state: GameState, store: Store, bus: Bus, save_every: int) -> None:
        self.state = state
        self.store = store
        self.bus = bus
        self.save_every = save_every
        self.speed = 1.0
        self.engine = build_engine(state)
        self.lock = asyncio.Lock()
        self.turn_ms = 0.0
        self.last_error: str | None = None
        self._loop: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()

    @property
    def running(self) -> bool:
        return self._loop is not None and not self._loop.done()

    def status(self) -> dict[str, Any]:
        return {"id": self.state.id, "status": self.state.status.value, "turn": self.state.turn, "speed": self.speed,
                "outcome": self.state.outcome, "turn_ms": round(self.turn_ms, 1), "error": self.last_error}

    # --- controls ------------------------------------------------------------------

    async def start(self) -> None:
        if self.state.status == GameStatus.FINISHED:
            raise Refused("this game is over; reset it to play again")
        if not self.running:
            self.last_error = None
            self.state.status = GameStatus.RUNNING
            self._loop = asyncio.create_task(self._run(), name=f"game-{self.state.id}")
            await self._announce()

    async def pause(self) -> None:
        if self.state.status == GameStatus.RUNNING:
            self.state.status = GameStatus.PAUSED
        self._wake.set()
        if self._loop and self._loop is not asyncio.current_task():
            await self._loop  # let the turn in progress finish, so nothing is half done
        self._loop = None
        async with self.lock:
            await self.store.record(self.state, None, [], full=True)
        await self._announce()

    async def step(self) -> None:
        if self.running:
            raise Refused("pause the game before stepping")
        if self.state.status == GameStatus.FINISHED:
            raise Refused("this game is over")
        self.state.status = GameStatus.PAUSED
        self.last_error = None
        try:
            await self._turn(full=True)
        except Exception as error:
            await self._recover(error)
            raise Refused(self.last_error) from error

    def set_speed(self, speed: float) -> None:
        self.speed = min(MAX_SPEED, max(MIN_SPEED, speed))
        self._wake.set()

    async def inject(self, key: str) -> list[GameEvent]:
        """An operator causes a world event between turns, through the same rules nature uses."""
        if key not in CATALOG:
            raise KeyError(key)
        async with self.lock:
            if self.state.status == GameStatus.FINISHED:
                raise Refused("this game is over")
            ctx = TurnContext(self.state)
            if not trigger(ctx, key, "operator"):
                raise Refused(f"{CATALOG[key].name} has nothing to act on right now")
            picture = frame(self.state)
            await self.store.record(self.state, picture, ctx.events, full=True)
        await self._publish("turn", frame=picture, events=[e.model_dump(mode="json") for e in ctx.events])
        return ctx.events

    async def change_rules(self, patch: dict[str, Any]) -> Rules:
        """Change live rules. Sections that shape the world only apply to a new game."""
        fixed = sorted(set(patch) - set(LIVE_SECTIONS))
        if fixed:
            raise Refused(f"{', '.join(fixed)} can only be set when a game is created")
        async with self.lock:
            merged = merge(self.state.rules.model_dump(mode="json"), patch)
            self.state.rules = Rules.model_validate(merged)
            ctx = TurnContext(self.state)
            ctx.emit(EventType.OPERATOR, f"The rules changed: {', '.join(sorted(patch))}.", patch=patch)
            await self.store.record(self.state, None, ctx.events, full=True)
        await self._publish("rules", rules=self.state.rules.model_dump(mode="json"),
                            events=[e.model_dump(mode="json") for e in ctx.events])
        return self.state.rules

    # --- the loop ---------------------------------------------------------------------

    async def _run(self) -> None:
        while self.state.status == GameStatus.RUNNING:
            started = time.perf_counter()
            try:
                await self._turn(full=(self.state.turn + 1) % self.save_every == 0)
            except Exception as error:
                await self._recover(error)
                return
            self._wake.clear()
            if self.state.status != GameStatus.RUNNING:
                return
            left = 1 / self.speed - (time.perf_counter() - started)
            if left > 0:
                try:
                    await asyncio.wait_for(self._wake.wait(), left)
                except TimeoutError:
                    pass
            else:
                await asyncio.sleep(0)

    async def _turn(self, *, full: bool) -> None:
        async with self.lock:
            started = time.perf_counter()
            result = await self.engine.step(self.state)
            self.turn_ms = (time.perf_counter() - started) * 1000
            over = self.state.status == GameStatus.FINISHED
            picture = frame(self.state)
            await self.store.record(self.state, picture, result.events, full=full or over)
        log.info("turn", extra={"game": self.state.id, "turn": result.turn, "ms": round(self.turn_ms, 1),
                                "agents": result.stats.alive if result.stats else 0, "events": len(result.events),
                                "llm_calls": self.state.llm_calls})
        await self._publish("turn", frame=picture, events=[e.model_dump(mode="json") for e in result.events])

    async def _recover(self, error: Exception) -> None:
        """The failed turn may be half applied, so go back to the last complete save."""
        log.error("turn failed", exc_info=error, extra={"game": self.state.id, "turn": self.state.turn})
        saved = await self.store.load(self.state.id)
        if saved:
            self.state = saved
            self.engine = build_engine(saved)
        self.state.status = GameStatus.PAUSED
        self.last_error = f"A turn failed ({type(error).__name__}). The game went back to turn {self.state.turn}."
        await self.store.record(self.state, None, [], full=True)
        await self._announce()

    # --- viewers -------------------------------------------------------------------------

    async def _publish(self, kind: str, **body: Any) -> None:
        payload = {"type": kind, "status": self.status(), **body}
        await self.bus.publish(self.state.id, json.dumps(payload, default=str, separators=(",", ":")))

    async def _announce(self) -> None:
        await self._publish("status")

    def picture(self) -> dict[str, Any]:
        return {"meta": meta(self.state), "status": self.status(), "frame": frame(self.state)}


def merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in patch.items():
        both = isinstance(value, dict) and isinstance(result.get(key), dict)
        result[key] = merge(result[key], value) if both and key != "stock" else value
    return result


class Sessions:
    """All games this process knows about, restored from the store on demand."""

    def __init__(self, store: Store, bus: Bus, save_every: int) -> None:
        self.store = store
        self.bus = bus
        self.save_every = save_every
        self._games: dict[str, GameSession] = {}
        self._guard = asyncio.Lock()

    async def create(self, name: str, seed: int | None, rules: Rules) -> GameSession:
        seed = seed if seed is not None else random.SystemRandom().randrange(1, 1_000_000)
        if rules.mind.model is None and rules.mind.provider in DEFAULT_MODELS:  # so the game records what it used
            mind = rules.mind.model_copy(update={"model": DEFAULT_MODELS[rules.mind.provider]})
            rules = rules.model_copy(update={"mind": mind})
        state, events = new_game(uuid.uuid4().hex[:12], name, seed, rules)
        session = GameSession(state, self.store, self.bus, self.save_every)
        await self.store.create(state, frame(state), events)
        self._games[state.id] = session
        return session

    async def get(self, game_id: str) -> GameSession | None:
        async with self._guard:
            if game_id in self._games:
                return self._games[game_id]
            try:
                state = await self.store.load(game_id)
            except ValidationError as error:
                raise Refused("this game was saved by an incompatible version") from error
            if state is None:
                return None
            if state.status == GameStatus.RUNNING:  # the process that ran it is gone
                state.status = GameStatus.PAUSED
            self._games[game_id] = GameSession(state, self.store, self.bus, self.save_every)
            return self._games[game_id]

    async def remove(self, game_id: str) -> None:
        session = self._games.get(game_id)
        if session and session.running:
            await session.pause()
        self._games.pop(game_id, None)
        await self.store.delete(game_id)

    async def close(self) -> None:
        for session in self._games.values():
            if session.running:
                await session.pause()

    def metrics(self) -> dict[str, float]:
        games = list(self._games.values())
        return {
            "expedition_games_loaded": len(games),
            "expedition_games_running": sum(1 for g in games if g.running),
            "expedition_agents_alive": sum(len(g.state.living()) for g in games),
            "expedition_agents_created_total": sum(len(g.state.agents) for g in games),
            "expedition_llm_calls_total": sum(g.state.llm_calls for g in games),
            "expedition_llm_tokens_total": sum(g.state.llm_tokens for g in games),
            "expedition_turn_milliseconds": max((g.turn_ms for g in games), default=0),
        }
