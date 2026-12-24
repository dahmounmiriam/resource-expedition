"""The whole server over HTTP and WebSocket."""

import json
import os
import time

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from expedition.api.app import create_app
from expedition.infra.settings import Settings, get_settings

ORIGIN = "http://localhost:3200"


@pytest.fixture(params=["memory", *(["redis"] if os.getenv("TEST_REDIS_URL") else [])])
def client(request, tmp_path):
    redis = os.environ["TEST_REDIS_URL"] if request.param == "redis" else None
    settings = Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'api.db'}", log_level="ERROR", redis_url=redis,
                        cors_origins=ORIGIN, _env_file=None)
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def game(client):
    return client.post("/api/games", json={"seed": 4}).json()["meta"]["id"]


def wait_for(check, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_create_with_custom_rules(client):
    made = client.post("/api/games", json={"name": "Mine", "seed": 7, "rules": {"spawning": {"max_depth": 2}}}).json()
    rules = made["meta"]["rules"]["spawning"]
    assert (rules["max_depth"], rules["max_agents"]) == (2, 36)
    assert made["meta"]["seed"] == 7 and len(made["frame"]["agents"]) == 3
    assert client.get("/api/games").json()[0]["name"] == "Mine"


def test_a_game_records_which_model_it_uses(client):
    def model(mind):
        return client.post("/api/games", json={"rules": {"mind": mind}}).json()["meta"]["rules"]["mind"]["model"]

    assert model({"provider": "ollama"}) == "qwen2.5vl:7b"
    assert model({"provider": "ollama", "model": "other"}) == "other"
    assert model({"provider": "mock"}) is None


def test_keys_in_the_env_file_reach_the_model_clients(monkeypatch):
    """The clients read the environment, so the file has to end up there. Existing variables win."""
    seen = []
    monkeypatch.setattr("expedition.infra.settings.load_dotenv", seen.append)
    get_settings.cache_clear()
    get_settings()
    get_settings.cache_clear()
    assert [path.name for path in seen] == [".env"] and (seen[0].parent / "backend").is_dir()


@pytest.mark.parametrize("body", [
    {"rules": {"spawning": {"max_agents": 99999}}}, {"rules": {"spawning": {"max_depht": 2}}},
    {"rules": {"nonsense": 1}}, {"name": ""}, {"seed": -1}, {"rules": {"mind": {"provider": "skynet"}}},
])
def test_bad_rules_are_refused_with_a_reason(client, body):
    answer = client.post("/api/games", json=body)
    assert answer.status_code == 422 and answer.json()["detail"]


def test_start_pause_resume_and_speed(client, game):
    def turn():
        return client.get(f"/api/games/{game}").json()["status"]["turn"]

    client.post(f"/api/games/{game}/speed", json={"speed": 20})
    assert client.post(f"/api/games/{game}/start").json()["status"] == "running"
    assert wait_for(lambda: turn() >= 3)
    paused = client.post(f"/api/games/{game}/pause").json()
    assert paused["status"] == "paused"
    time.sleep(0.2)
    assert turn() == paused["turn"], "a paused game stands still"
    client.post(f"/api/games/{game}/resume")
    assert wait_for(lambda: turn() > paused["turn"])
    assert client.post(f"/api/games/{game}/step").status_code == 409
    assert client.post(f"/api/games/{game}/speed", json={"speed": 500}).status_code == 422


def test_step_then_look_back(client, game):
    for _ in range(3):
        client.post(f"/api/games/{game}/step")
    assert [client.get(f"/api/games/{game}/frames/{t}").json()["turn"] for t in range(4)] == [0, 1, 2, 3]
    assert client.get(f"/api/games/{game}/frames/9").status_code == 404
    assert len(client.get(f"/api/games/{game}/history").json()) == 3


def test_reset_starts_over_and_keeps_the_old_game(client, game):
    for _ in range(4):
        client.post(f"/api/games/{game}/step")
    first = client.get(f"/api/games/{game}/frames/0").json()
    fresh = client.post(f"/api/games/{game}/reset").json()
    assert fresh["meta"]["id"] != game and fresh["status"]["turn"] == 0
    assert fresh["frame"]["agents"] == first["agents"], "the same seed gives the same start"
    assert client.get(f"/api/games/{game}").json()["status"]["turn"] == 4


def test_inspecting_an_agent(client, game):
    for _ in range(6):
        client.post(f"/api/games/{game}/step")
    agents = client.get(f"/api/games/{game}").json()["frame"]["agents"]
    for a in agents:
        seen = client.get(f"/api/games/{game}/agents/{a['id']}").json()
        assert {"personality", "skills", "tools", "objectives", "memory", "activity", "metrics", "tasks", "children",
                "trust", "inventory"} <= set(seen)
    assert client.get(f"/api/games/{game}/agents/nobody").status_code == 404


def test_personas_cover_every_agent_and_stay_the_same(client, game):
    before = client.get(f"/api/games/{game}/personas").json()
    for _ in range(12):
        assert client.post(f"/api/games/{game}/step").status_code == 200
    after = client.get(f"/api/games/{game}/personas").json()
    everyone = {a["id"] for a in client.get(f"/api/games/{game}/frames/12").json()["agents"]}
    assert everyone <= set(after)
    assert all(after[key] == persona for key, persona in before.items())
    assert set(next(iter(after.values()))) == {"skills", "tools", "personality"}


def test_injecting_events(client, game):
    assert client.post(f"/api/games/{game}/inject", json={"event": "storm"}).json()["events"][0]["type"] == "world_event"
    assert client.get(f"/api/games/{game}").json()["frame"]["effects"][0]["kind"] == "storm"
    assert client.post(f"/api/games/{game}/inject", json={"event": "zombies"}).status_code == 404
    nothing_to_ruin = client.post(f"/api/games/{game}/inject", json={"event": "blight"})
    assert nothing_to_ruin.status_code == 409


def test_live_rules_change_but_the_world_does_not(client, game):
    changed = client.patch(f"/api/games/{game}/rules", json={"spawning": {"max_agents": 4}})
    assert changed.json()["spawning"]["max_agents"] == 4
    assert client.patch(f"/api/games/{game}/rules", json={"world": {"width": 40}}).status_code == 409
    assert client.patch(f"/api/games/{game}/rules", json={"spawning": {"max_agents": -1}}).status_code == 422
    for _ in range(15):
        client.post(f"/api/games/{game}/step")
    frame = client.get(f"/api/games/{game}").json()["frame"]
    assert sum(a["alive"] for a in frame["agents"]) <= 4


def test_watching_live(client, game):
    with client.websocket_connect(f"/ws/games/{game}", headers={"origin": ORIGIN}) as socket:
        hello = json.loads(socket.receive_text())
        assert hello["type"] == "hello" and hello["frame"]["turn"] == 0 and hello["events"]
        seen = hello["events"][-1]["seq"]
        for expected in (1, 2, 3):
            client.post(f"/api/games/{game}/step")
            update = json.loads(socket.receive_text())
            assert update["type"] == "turn" and update["frame"]["turn"] == expected
            assert [e["seq"] for e in update["events"]] == list(range(seen + 1, seen + 1 + len(update["events"])))
            seen = update["events"][-1]["seq"]
        client.post(f"/api/games/{game}/inject", json={"event": "aurora"})
        assert json.loads(socket.receive_text())["events"][0]["data"]["event"] == "aurora"
        socket.close()
        time.sleep(0.3)  # the test client cancels the server side at once, which would interrupt unsubscribing


def test_viewers_who_leave_are_forgotten(client, game):
    bus = client.app.state.sessions.bus
    if not hasattr(bus, "_listeners"):
        pytest.skip("only the in-memory bus tracks viewers itself")
    with client.websocket_connect(f"/ws/games/{game}") as socket:
        socket.receive_text()
        assert len(bus._listeners[game]) == 1
    assert wait_for(lambda: not bus._listeners[game])


def test_other_websites_cannot_watch_or_control(client, game):
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(f"/ws/games/{game}",
                                                                      headers={"origin": "http://evil.example"}):
        pass
    assert client.post(f"/api/games/{game}/start", headers={"origin": "http://evil.example"}).status_code == 403
    assert client.post(f"/api/games/{game}/step", headers={"origin": ORIGIN}).status_code == 200


def test_unknown_games(client):
    assert client.get("/api/games/nope").status_code == 404
    with client.websocket_connect("/ws/games/nope") as socket, pytest.raises(WebSocketDisconnect):
        socket.receive_text()


def test_keys_never_reach_the_browser(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-very-secret")
    made = client.post("/api/games", json={"rules": {"mind": {"provider": "anthropic", "llm_agents_per_turn": 0}}})
    everything = made.text + client.get("/api/providers").text + client.get("/api/rules").text
    assert "secret" not in everything


def test_metrics_and_health(client, game):
    assert client.get("/health").json() == {"status": "ok"}
    assert "expedition_agents_alive 3" in client.get("/metrics").text


def test_delete(client, game):
    assert client.delete(f"/api/games/{game}").status_code == 204
    assert client.get(f"/api/games/{game}").status_code == 404
