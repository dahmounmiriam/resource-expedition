"""HTTP and WebSocket interface."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..domain.rules import LIVE_SECTIONS, Rules
from ..engine.environment import CATALOG
from ..infra.bus import create_bus
from ..infra.logs import configure_logging
from ..infra.settings import Settings, get_settings
from ..infra.store import Store
from ..llm.providers import provider_status
from .sessions import MAX_SPEED, MIN_SPEED, GameSession, Refused, Sessions, merge
from .views import agent_detail, personas

log = logging.getLogger("expedition.api")


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewGame(_Body):
    name: str = Field("The Resource Expedition", min_length=1, max_length=80)
    seed: int | None = Field(None, ge=0, le=2**31 - 1)
    rules: dict[str, Any] = Field(default_factory=dict, description="Overrides merged into the defaults")


class Speed(_Body):
    speed: float = Field(ge=MIN_SPEED, le=MAX_SPEED, description="Turns per second")


class Injection(_Body):
    event: str


def parse_rules(patch: dict[str, Any]) -> Rules:
    try:
        return Rules.model_validate(merge(Rules().model_dump(mode="json"), patch))
    except ValidationError as error:
        raise HTTPException(422, _problems(error)) from error


def _problems(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()[:5])


def sessions(request: Request) -> Sessions:
    return request.app.state.sessions


async def current(game_id: str, request: Request) -> GameSession:
    session = await request.app.state.sessions.get(game_id)
    if not session:
        raise HTTPException(404, "no such game")
    return session


# FastAPI resolves annotations at module level, so these cannot live inside create_app.
All = Annotated[Sessions, Depends(sessions)]
Game = Annotated[GameSession, Depends(current)]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level, settings.log_json)
        store, bus = Store(settings.database_url), create_bus(settings.redis_url)
        await store.open()
        app.state.sessions = Sessions(store, bus, settings.save_every_turns)
        yield
        await app.state.sessions.close()
        await bus.close()
        await store.close()

    app = FastAPI(title="The Resource Expedition", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def same_site_only(request: Request, call_next: Any) -> Any:
        """Another website open in the same browser must not be able to run games or spend tokens."""
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in settings.origins:
            return JSONResponse({"detail": "this origin is not allowed"}, 403)
        return await call_next(request)

    @app.exception_handler(Refused)
    async def refused(_: Request, error: Refused) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    # --- reference -----------------------------------------------------------------

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics(games: All) -> str:
        return "".join(f"# TYPE {k} gauge\n{k} {v}\n" for k, v in games.metrics().items())

    @app.get("/api/rules")
    async def rules() -> dict[str, Any]:
        return {"defaults": Rules().model_dump(mode="json"), "schema": Rules.model_json_schema(),
                "live": list(LIVE_SECTIONS)}

    @app.get("/api/world-events")
    async def world_events() -> list[dict[str, str]]:
        return [{"key": e.key, "name": e.name, "description": e.description} for e in CATALOG.values()]

    @app.get("/api/providers")
    async def providers() -> list[dict]:
        return provider_status()

    # --- games -----------------------------------------------------------------------

    @app.get("/api/games")
    async def list_games(games: All) -> list[dict]:
        return await games.store.games()

    @app.post("/api/games", status_code=201)
    async def create_game(body: NewGame, games: All) -> dict[str, Any]:
        return (await games.create(body.name, body.seed, parse_rules(body.rules))).picture()

    @app.get("/api/games/{game_id}")
    async def get_game(game: Game) -> dict[str, Any]:
        return game.picture()

    @app.delete("/api/games/{game_id}", status_code=204)
    async def delete_game(game: Game, games: All) -> None:
        await games.remove(game.state.id)

    @app.post("/api/games/{game_id}/start")
    @app.post("/api/games/{game_id}/resume")
    async def start(game: Game) -> dict[str, Any]:
        await game.start()
        return game.status()

    @app.post("/api/games/{game_id}/pause")
    async def pause(game: Game) -> dict[str, Any]:
        await game.pause()
        return game.status()

    @app.post("/api/games/{game_id}/step")
    async def step(game: Game) -> dict[str, Any]:
        await game.step()
        return game.status()

    @app.post("/api/games/{game_id}/speed")
    async def speed(body: Speed, game: Game) -> dict[str, Any]:
        game.set_speed(body.speed)
        return game.status()

    @app.post("/api/games/{game_id}/reset", status_code=201)
    async def reset(game: Game, games: All, body: NewGame | None = None) -> dict[str, Any]:
        """Start over as a new game with the same rules, keeping the old one for replay."""
        if game.running:
            await game.pause()
        old = game.state
        merged = merge(old.rules.model_dump(mode="json"), body.rules) if body else old.rules.model_dump(mode="json")
        try:
            fresh = Rules.model_validate(merged)
        except ValidationError as error:
            raise HTTPException(422, _problems(error)) from error
        seed = body.seed if body and body.seed is not None else old.seed
        return (await games.create(body.name if body else old.name, seed, fresh)).picture()

    @app.post("/api/games/{game_id}/inject")
    async def inject(body: Injection, game: Game) -> dict[str, Any]:
        try:
            events = await game.inject(body.event)
        except KeyError as error:
            raise HTTPException(404, "no such world event") from error
        return {"events": [e.model_dump(mode="json") for e in events]}

    @app.patch("/api/games/{game_id}/rules")
    async def change_rules(patch: dict[str, Any], game: Game) -> dict[str, Any]:
        try:
            return (await game.change_rules(patch)).model_dump(mode="json")
        except ValidationError as error:
            raise HTTPException(422, _problems(error)) from error

    # --- inspection and replay ----------------------------------------------------------

    @app.get("/api/games/{game_id}/personas")
    async def all_personas(game: Game) -> dict[str, Any]:
        return personas(game.state)

    @app.get("/api/games/{game_id}/agents/{agent_id}")
    async def agent(agent_id: str, game: Game, games: All) -> dict[str, Any]:
        found = game.state.agents.get(agent_id)
        if not found:
            raise HTTPException(404, "no such agent")
        activity = await games.store.events(game.state.id, agent=agent_id, limit=40)
        return agent_detail(game.state, found) | {"activity": activity[::-1]}

    @app.get("/api/games/{game_id}/events")
    async def events(
        game: Game, games: All, turn_from: int | None = None, turn_to: int | None = None,
        types: Annotated[list[str] | None, Query()] = None, agent: str | None = None,
        limit: Annotated[int, Query(ge=1, le=2000)] = 200,
    ) -> list[dict]:
        return await games.store.events(game.state.id, turn_from=turn_from, turn_to=turn_to, types=types, agent=agent,
                                        limit=limit)

    @app.get("/api/games/{game_id}/frames/{turn}")
    async def one_frame(turn: int, game: Game, games: All) -> dict:
        found = await games.store.frame(game.state.id, turn)
        if found is None:
            raise HTTPException(404, "no such turn")
        return found

    @app.get("/api/games/{game_id}/history")
    async def history(game: Game) -> list[dict]:
        return [s.model_dump(mode="json") for s in game.state.history]

    # --- live -------------------------------------------------------------------------------

    @app.websocket("/ws/games/{game_id}")
    async def live(socket: WebSocket, game_id: str) -> None:
        origin = socket.headers.get("origin")
        if origin and origin not in settings.origins:
            await socket.close(1008)
            return
        games: Sessions = socket.app.state.sessions
        session = await games.get(game_id)
        await socket.accept()
        if not session:
            await socket.close(4404)
            return

        async def send() -> None:
            # Subscribe before the first picture, so no turn can slip between them.
            async with games.bus.subscribe(game_id) as stream:
                recent = await games.store.events(game_id, limit=250)
                history = [s.model_dump(mode="json") for s in session.state.history]
                await socket.send_text(json.dumps(
                    {"type": "hello", **session.picture(), "events": recent, "history": history}, default=str))
                async for payload in stream:
                    await socket.send_text(payload)

        async def watch() -> None:
            while True:  # viewers send nothing; this only notices them leaving
                await socket.receive_text()

        jobs = [asyncio.create_task(send()), asyncio.create_task(watch())]
        try:
            await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for job in jobs:
                job.cancel()
            for result in await asyncio.gather(*jobs, return_exceptions=True):
                if isinstance(result, Exception) and not isinstance(result, WebSocketDisconnect | RuntimeError):
                    log.error("live view failed", exc_info=result)

    return app


app = create_app()
