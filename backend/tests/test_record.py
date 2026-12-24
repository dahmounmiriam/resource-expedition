"""A recording must hold everything the dashboard asks a server for."""

from expedition.domain.rules import Rules
from expedition.record import record


async def test_a_recording_is_complete_and_repeatable():
    rules = Rules(max_turns=20)
    made = await record(4, rules=rules)
    assert [f["turn"] for f in made["frames"]] == list(range(made["status"]["turn"] + 1))
    assert made["status"]["status"] == made["frames"][-1]["status"] == "finished"
    assert [e["seq"] for e in made["events"]] == list(range(1, len(made["events"]) + 1))
    assert [s["turn"] for s in made["history"]][-1] == made["status"]["turn"]
    everyone = {a["id"] for f in made["frames"] for a in f["agents"]}
    assert everyone == set(made["personas"]) == set(made["agents"])
    assert await record(4, rules=rules) == made
