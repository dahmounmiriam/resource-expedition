"""Play one game to its end and save all of it to one file, which the dashboard can play back without a server.

python -m expedition.record --seed 10 --out ../frontend/public/recording.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from .agents.mind import AgentMind
from .api.views import agent_detail, frame, meta, personas
from .domain.enums import GameStatus
from .domain.rules import Rules
from .engine.engine import Engine, new_game


async def record(seed: int, name: str = "The Resource Expedition", rules: Rules | None = None) -> dict[str, Any]:
    """The same seed and rules always give the same recording, because it uses the built-in reasoner."""
    state, events = new_game(f"seed-{seed}", name, seed, rules)
    engine = Engine(AgentMind(state.rules.mind))
    frames = [frame(state)]
    state.status = GameStatus.RUNNING
    while state.status != GameStatus.FINISHED:
        events += (await engine.step(state)).events
        frames.append(frame(state))
    return {
        "meta": meta(state),
        "status": {"id": state.id, "status": state.status.value, "turn": state.turn, "speed": 1.0,
                   "outcome": state.outcome, "turn_ms": 0.0, "error": None},
        "frames": frames,
        "events": [e.model_dump(mode="json") for e in events],
        "history": [s.model_dump(mode="json") for s in state.history],
        "personas": personas(state),
        "agents": {a.id: agent_detail(state, a) for a in state.agents.values()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    recording = asyncio.run(record(options.seed))
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps(recording, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    status = recording["status"]
    print(f"{status['turn']} turns, {len(recording['agents'])} agents, {status['outcome']}, "
          f"{options.out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
