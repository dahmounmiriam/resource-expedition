"""Persistence. Games, their full state, one frame per turn for replay, and the event log."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, delete, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from ..domain.models import GameEvent, GameState

Json = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class GameRow(Base):
    __tablename__ = "games"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    seed: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    outcome: Mapped[str | None] = mapped_column(String(20))
    turn: Mapped[int] = mapped_column(Integer, default=0)
    provider: Mapped[str] = mapped_column(String(20), default="mock")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    saved_turn: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[str] = mapped_column(Text, deferred=True)


class FrameRow(Base):
    __tablename__ = "frames"

    game_id: Mapped[str] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    turn: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(Json)


class EventRow(Base):
    __tablename__ = "events"
    __table_args__ = (Index("ix_events_turn", "game_id", "turn"), Index("ix_events_actor", "game_id", "actor"))

    game_id: Mapped[str] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    turn: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(30))
    actor: Mapped[str | None] = mapped_column(String(20))
    target: Mapped[str | None] = mapped_column(String(20))
    team: Mapped[str | None] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(Json)


class Store:
    def __init__(self, url: str) -> None:
        self.engine: AsyncEngine = create_async_engine(url, pool_pre_ping=True)
        self.session = async_sessionmaker(self.engine, expire_on_commit=False)

    async def open(self) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def close(self) -> None:
        await self.engine.dispose()

    # --- writing --------------------------------------------------------------------

    async def create(self, state: GameState, frame: dict, events: list[GameEvent]) -> None:
        now = datetime.now(UTC)
        async with self.session.begin() as db:
            db.add(GameRow(id=state.id, name=state.name, seed=state.seed, status=state.status, outcome=None, turn=0,
                           provider=state.rules.mind.provider, created_at=now, updated_at=now, saved_turn=0,
                           state=state.model_dump_json()))
            await db.flush()
            db.add(FrameRow(game_id=state.id, turn=state.turn, data=frame))
            db.add_all(self._rows(state.id, events))

    async def record(self, state: GameState, frame: dict | None, events: list[GameEvent], *, full: bool) -> None:
        """Save a turn in one transaction. `full` also saves the state the game can resume from."""
        async with self.session.begin() as db:
            row = await db.get_one(GameRow, state.id)
            row.status, row.outcome, row.turn = state.status, state.outcome, state.turn
            row.updated_at = datetime.now(UTC)
            if full:
                row.state, row.saved_turn = state.model_dump_json(), state.turn
            if frame is not None:
                await db.merge(FrameRow(game_id=state.id, turn=state.turn, data=frame))
            db.add_all(self._rows(state.id, events))

    @staticmethod
    def _rows(game_id: str, events: list[GameEvent]) -> list[EventRow]:
        return [EventRow(game_id=game_id, **e.model_dump(mode="json")) for e in events]

    async def delete(self, game_id: str) -> None:
        async with self.session.begin() as db:
            for table in (EventRow, FrameRow):
                await db.execute(delete(table).where(table.game_id == game_id))
            await db.execute(delete(GameRow).where(GameRow.id == game_id))

    # --- reading ----------------------------------------------------------------------

    async def load(self, game_id: str) -> GameState | None:
        """Restore a game from its last full save, dropping turns recorded after it."""
        async with self.session.begin() as db:
            found = (await db.execute(select(GameRow.state, GameRow.saved_turn).where(GameRow.id == game_id))).first()
            if not found:
                return None
            state = GameState.model_validate_json(found.state)
            last = state.counters.get("event", 0)
            await db.execute(delete(EventRow).where(EventRow.game_id == game_id, EventRow.seq > last))
            await db.execute(delete(FrameRow).where(FrameRow.game_id == game_id, FrameRow.turn > state.turn))
            return state

    async def games(self) -> list[dict]:
        columns = (GameRow.id, GameRow.name, GameRow.seed, GameRow.status, GameRow.outcome, GameRow.turn,
                   GameRow.provider, GameRow.created_at)
        async with self.session() as db:
            rows = await db.execute(select(*columns).order_by(GameRow.created_at.desc()).limit(50))
            return [dict(r._mapping) for r in rows]

    async def frame(self, game_id: str, turn: int) -> dict | None:
        async with self.session() as db:
            return (await db.execute(
                select(FrameRow.data).where(FrameRow.game_id == game_id, FrameRow.turn == turn))).scalar_one_or_none()

    async def frames(self, game_id: str, first: int, last: int) -> list[dict]:
        async with self.session() as db:
            rows = await db.execute(select(FrameRow.data).where(
                FrameRow.game_id == game_id, FrameRow.turn >= first, FrameRow.turn <= last).order_by(FrameRow.turn))
            return list(rows.scalars())

    async def events(
        self, game_id: str, *, turn_from: int | None = None, turn_to: int | None = None, types: list[str] | None = None,
        agent: str | None = None, limit: int = 200,
    ) -> list[dict]:
        """The most recent matching events, oldest first."""
        query = select(EventRow).where(EventRow.game_id == game_id)
        if turn_from is not None:
            query = query.where(EventRow.turn >= turn_from)
        if turn_to is not None:
            query = query.where(EventRow.turn <= turn_to)
        if types:
            query = query.where(EventRow.type.in_(types))
        if agent:
            query = query.where((EventRow.actor == agent) | (EventRow.target == agent))
        async with self.session() as db:
            rows = (await db.execute(query.order_by(EventRow.seq.desc()).limit(limit))).scalars()
            return [
                {"seq": r.seq, "turn": r.turn, "type": r.type, "text": r.text, "actor": r.actor, "target": r.target,
                 "team": r.team, "data": r.data}
                for r in rows
            ][::-1]

    async def count_events(self, game_id: str) -> int:
        async with self.session() as db:
            return (await db.execute(select(func.count()).where(EventRow.game_id == game_id))).scalar_one()
