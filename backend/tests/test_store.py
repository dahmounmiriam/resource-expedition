"""Saving, restoring and replaying. Set TEST_DATABASE_URL to run these against Postgres too."""

import os
import uuid

import pytest

from expedition.api.sessions import Refused, Sessions
from expedition.api.views import frame
from expedition.domain.enums import GameStatus
from expedition.domain.rules import Rules
from expedition.infra.bus import MemoryBus
from expedition.infra.store import Store

URLS = ["sqlite", *([os.environ["TEST_DATABASE_URL"]] if os.getenv("TEST_DATABASE_URL") else [])]


@pytest.fixture(params=URLS, ids=lambda u: u.split("+")[0].split(":")[0])
async def store(request, tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}" if request.param == "sqlite" else request.param
    store = Store(url)
    await store.open()
    yield store
    await store.close()


async def play_some(store, turns=12, save_every=5):
    sessions = Sessions(store, MemoryBus(), save_every)
    session = await sessions.create(f"test {uuid.uuid4().hex[:6]}", 4, Rules())
    for _ in range(turns):
        await session.step()
    return sessions, session


async def test_every_turn_can_be_replayed(store):
    _, session = await play_some(store)
    frames = await store.frames(session.state.id, 0, 99)
    assert [f["turn"] for f in frames] == list(range(13))
    assert frames[-1] == frame(session.state)
    events = await store.events(session.state.id, limit=2000)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


async def test_a_game_survives_a_restart(store):
    _, session = await play_some(store)
    again = await Sessions(store, MemoryBus(), 5).get(session.state.id)
    assert again.state.model_dump_json() == session.state.model_dump_json()
    await again.step()
    assert again.state.turn == 13


async def test_a_crash_between_saves_goes_back_cleanly(store):
    """Turns recorded after the last full save are dropped, then played again without clashing."""
    _, session = await play_some(store, 5)
    session.state.status = GameStatus.RUNNING
    for _ in range(2):
        await session._turn(full=False)
    again = await Sessions(store, MemoryBus(), 5).get(session.state.id)
    assert again.state.turn == 5 and again.state.status == GameStatus.PAUSED
    assert len(await store.frames(session.state.id, 0, 99)) == 6
    await again.step(), await again.step()
    assert again.state.model_dump(exclude={"status"}) == session.state.model_dump(exclude={"status"})


async def test_a_failed_turn_is_undone(store):
    _, session = await play_some(store, 3)
    before = session.state.model_dump_json()

    async def fails(state):
        state.turn += 1
        state.agents.clear()
        raise RuntimeError("boom")

    session.engine.step = fails
    with pytest.raises(Refused, match="went back to turn 3"):
        await session.step()
    assert session.state.model_dump_json() == before
    await session.step()
    assert session.state.turn == 4 and session.last_error is None


async def test_events_can_be_filtered(store):
    _, session = await play_some(store)
    game = session.state.id
    assert {e["type"] for e in await store.events(game, types=["agent_created"])} == {"agent_created"}
    assert {e["turn"] for e in await store.events(game, turn_from=3, turn_to=4)} == {3, 4}
    someone = next(iter(session.state.agents))
    assert all(someone in (e["actor"], e["target"]) for e in await store.events(game, agent=someone))


async def test_deleting_a_game_leaves_nothing(store):
    sessions, session = await play_some(store, 2)
    game = session.state.id
    await sessions.remove(game)
    assert await store.load(game) is None
    assert await store.frames(game, 0, 9) == [] and await store.events(game) == []
