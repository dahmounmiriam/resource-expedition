"""The reasoner, what agents can and cannot know, and language models that misbehave."""

import asyncio

import pytest

from expedition.agents import consult
from expedition.agents.mind import AgentMind
from expedition.agents.options import choices
from expedition.agents.situation import Situation
from expedition.agents.staffing import assess
from expedition.domain.actions import Decision, Spawn
from expedition.domain.enums import AgentState, EventType
from expedition.domain.rules import MindRules, Rules
from expedition.engine.context import TurnContext
from expedition.engine.engine import Engine
from expedition.engine.perception import Perception, sense
from expedition.llm.base import Completion, LLMError
from expedition.llm.providers import provider_status

from .helpers import (
    C,
    G,
    R,
    ScriptedMind,
    T,
    add_agent,
    add_node,
    add_settlement,
    add_team,
    blank_world,
    play,
)


def look(state, agent):
    sense(TurnContext(state), agent)
    return Perception(state).observe(agent)


# --- perception ------------------------------------------------------------------


def test_agents_only_know_what_they_have_seen():
    state = blank_world()
    a = add_agent(state, "a", pos=(3, 3))
    add_agent(state, "b", pos=(20, 12))
    near, far = add_node(state, R.FOOD, (4, 3)), add_node(state, R.ORE, (20, 11))
    obs = look(state, a)
    assert [n.id for n in obs.nodes] == [near.id]
    assert obs.agents == [] and far.id not in a.memory.nodes


def test_beliefs_go_stale_until_checked():
    state = blank_world()
    a = add_agent(state, "a", pos=(3, 3))
    node = add_node(state, R.FOOD, (4, 3), 50)
    look(state, a)
    a.pos, node.amount = (20, 12), 5
    assert look(state, a).nodes[0].amount == 50
    a.pos = (3, 3)
    assert look(state, a).nodes[0].amount == 5


def test_a_mind_cannot_change_the_world_through_what_it_sees():
    state = blank_world()
    a = add_agent(state, "a")
    add_node(state, R.FOOD, (5, 6))
    obs = look(state, a)
    before = state.model_dump_json()
    obs.me.inventory[R.CRYSTAL] = 999
    obs.me.energy = 1000
    obs.me.skills[C.COMBAT] = 9
    obs.nodes[0].amount = 0
    obs.org_stock[R.FOOD] = 999
    assert state.model_dump_json() == before


# --- deciding to create ------------------------------------------------------------


def overloaded(state):
    """One settled agent with much to do, rich enough to hire."""
    a = add_agent(state, "a", inventory={R.FOOD: 90.0, R.WOOD: 60.0}, skills={C.BUILDING: 0.8, C.STRATEGY: 0.7},
                  tools=[T.TOOLKIT], ambition=0.9, caution=0.2)
    add_node(state, R.FOOD, (5, 6)), add_node(state, R.WOOD, (6, 5)), add_node(state, R.ORE, (6, 6))
    add_settlement(state, add_team(TurnContext(state), a).id, food=10)
    return a


async def test_an_agent_designs_help_for_what_it_lacks():
    state = blank_world()
    a = overloaded(state)
    obs = look(state, a)
    decision = await AgentMind().decide(obs)
    assert isinstance(decision.primary, Spawn), decision.primary
    made = decision.primary.blueprints
    assert made and all(sum(b.skills.values()) <= obs.spawning.skill_budget + 1e-6 for b in made)
    assert sum(decision.staffing.demand.values()) > sum(decision.staffing.capacity.values())
    assert decision.primary.rationale


async def test_the_same_agent_does_not_create_when_it_may_not():
    rules = Rules()
    rules.spawning.max_depth = 0
    state = blank_world(rules)
    decision = await AgentMind().decide(look(state, overloaded(state)))
    assert not isinstance(decision.primary, Spawn)


def test_missing_capability_shows_up_in_the_assessment():
    state = blank_world()
    plan = assess(Situation(look(state, overloaded(state))))
    assert plan.assessment.missing


async def test_personality_changes_the_decision():
    """Same world, same skills. Only temperament differs: one weighs creating agents higher than the other."""
    weights = []
    for ambition, caution in ((0.95, 0.05), (0.05, 0.95)):
        state = blank_world()
        a = overloaded(state)
        a.personality.ambition, a.personality.caution = ambition, caution
        s = Situation(look(state, a))
        weights.append(max((c.score for c in choices(s, assess(s)) if isinstance(c.action, Spawn)), default=0))
    assert weights[0] > weights[1]


# --- determinism ----------------------------------------------------------------------


async def test_the_same_seed_replays_exactly_and_another_does_not():
    (one, log1), (two, log2), (other, _) = await asyncio.gather(play(4, 40), play(4, 40), play(5, 40))
    assert one.model_dump_json() == two.model_dump_json()
    assert [e.model_dump() for e in log1] == [e.model_dump() for e in log2]
    assert one.model_dump_json() != other.model_dump_json()


async def test_a_restored_game_continues_exactly_as_it_would_have():
    from expedition.domain.models import GameState

    straight, _ = await play(4, 30)
    half, _ = await play(4, 15)
    half = GameState.model_validate_json(half.model_dump_json())
    engine = Engine(AgentMind(half.rules.mind))
    for _ in range(15):
        await engine.step(half)
    assert half.model_dump_json() == straight.model_dump_json()


# --- the turn loop ----------------------------------------------------------------------


async def test_a_broken_mind_costs_only_its_owner_a_turn():
    state = blank_world()
    add_agent(state, "a"), add_agent(state, "b")

    class Broken(ScriptedMind):
        async def decide(self, obs):
            if obs.me.id == "a":
                raise RuntimeError("no")
            return await super().decide(obs)

    result = await Engine(Broken()).step(state)
    assert [e for e in result.events if e.type == EventType.LLM and e.actor == "a"]
    assert state.turn == 1 and all(a.state == AgentState.ACTIVE for a in state.agents.values())


async def test_a_mind_that_hangs_is_cut_off():
    state = blank_world()
    add_agent(state, "a")

    class Slow(ScriptedMind):
        async def decide(self, obs):
            await asyncio.sleep(30)

    result = await Engine(Slow(), decision_timeout=0.05).step(state)
    assert any("TimeoutError" in e.text for e in result.events)


async def test_minds_think_at_the_same_time():
    state = blank_world()
    for i in range(6):
        add_agent(state, f"a{i}")
    inside, peak = 0, 0

    class Counting(ScriptedMind):
        async def decide(self, obs):
            nonlocal inside, peak
            inside += 1
            peak = max(peak, inside)
            await asyncio.sleep(0.01)
            inside -= 1
            return await super().decide(obs)

    await Engine(Counting()).step(state)
    assert peak == 6


async def test_starving_agents_fail_and_an_empty_world_ends():
    state = blank_world()
    add_agent(state, "a", inventory={}, energy=1)
    state.rules.economy.rest_energy = 0
    engine = Engine(ScriptedMind())
    for _ in range(state.rules.termination.starvation_turns + 1):
        await engine.step(state)
    assert state.agents["a"].state == AgentState.FAILED
    assert state.outcome == "collapse"


# --- language models ------------------------------------------------------------------------


class FakeModel:
    provider, model = "fake", "fake-1"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    async def complete(self, system, prompt, schema, max_tokens):
        self.prompts.append(prompt)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            answer = await answer()
        return Completion(answer, 100)


def verdict(option=1, recruits=(), **changes):
    fields = {"option": option, "thought": "I have a plan.", "recruits": list(recruits), "answers": [],
              "say_to": "nobody", "say": "", "remember": ""}
    return consult.Verdict(**(fields | changes))


RECRUIT = consult.Recruit(role="Ore hauler", main_skill=C.GATHERING, second_skill=C.COMBAT, tools=[T.SPEAR], loyalty=0.7,
                          ambition=0.4, job="gather", resource=R.ORE, amount=30)


def ask(model, state, **limits):
    mind = AgentMind(MindRules(provider="anthropic", **limits), model)
    agent = overloaded(state)
    return mind, look(state, agent)


async def consulted(mind, obs) -> Decision:
    mind.begin_turn({obs.me.id: obs})
    return await mind.decide(obs)


async def test_a_model_can_design_its_own_recruits():
    state = blank_world()
    mind, obs = ask(FakeModel(verdict()), state)
    await consulted(mind, obs)
    labels = [line for line in mind.client.prompts[0].splitlines() if line[:2].strip(". ").isdigit()]
    option = next(i for i, line in enumerate(labels, 1) if "create" in line)
    mind.client.answers = [verdict(option, [RECRUIT], remember="Ore is scarce")]
    decision = await consulted(mind, obs)
    assert isinstance(decision.primary, Spawn)
    made = decision.primary.blueprints[0]
    assert made.role == "Ore hauler" and T.PICKAXE in made.tools, "ore needs a pickaxe, so it is packed"
    assert decision.source == "fake:fake-1" and decision.remember == "Ore is scarce"


async def test_an_unusable_answer_is_explained_and_asked_again():
    mind, obs = ask(FakeModel(verdict(99), verdict(1)), blank_world())
    decision = await consulted(mind, obs)
    assert decision.source == "fake:fake-1"
    assert "option must be between" in mind.client.prompts[1]


@pytest.mark.parametrize("failure", [LLMError("bad json"), LLMError("denied", retryable=False), verdict(99)])
async def test_an_agent_falls_back_to_its_own_judgement(failure):
    mind, obs = ask(FakeModel(failure), blank_world())
    decision = await consulted(mind, obs)
    assert decision.source != "fake:fake-1" and decision.primary
    report = mind.end_turn()
    assert report.notes and report.calls == (1 if getattr(failure, "retryable", True) is False else 2)


async def test_a_slow_model_times_out():
    async def forever():
        await asyncio.sleep(30)

    mind, obs = ask(FakeModel(forever), blank_world(), timeout_seconds=1, max_attempts=1)
    decision = await consulted(mind, obs)
    assert decision.primary and "timed out" in mind.end_turn().notes[0][1]


async def test_calls_and_tokens_are_capped():
    mind, obs = ask(FakeModel(verdict(1)), blank_world(), max_calls=3)
    for _ in range(6):
        await consulted(mind, obs)
    assert mind.budget.calls == 3
    mind, obs = ask(FakeModel(verdict(1)), blank_world(), max_tokens_total=150)
    for _ in range(6):
        await consulted(mind, obs)
    assert mind.budget.calls == 2


async def test_only_a_few_agents_ask_per_turn():
    state = blank_world()
    agents = [add_agent(state, f"a{i}") for i in range(8)]
    model = FakeModel(verdict(1))
    mind = AgentMind(MindRules(provider="anthropic", llm_agents_per_turn=2), model)
    observations = {a.id: look(state, a) for a in agents}
    mind.begin_turn(observations)
    await asyncio.gather(*(mind.decide(o) for o in observations.values()))
    assert len(model.prompts) == 2


async def test_repeated_failures_pause_model_use_then_it_resumes():
    model = FakeModel(LLMError("down"))
    mind, obs = ask(model, blank_world(), breaker_threshold=2, breaker_cooldown_turns=5)
    await consulted(mind, obs)
    assert len(model.prompts) == 2
    await consulted(mind, obs)
    assert len(model.prompts) == 2, "paused"
    obs.turn += 5
    model.answers = [verdict(1)]
    assert (await consulted(mind, obs)).source == "fake:fake-1"


async def test_the_budget_survives_a_restart():
    mind = AgentMind(MindRules(provider="anthropic", max_calls=5), FakeModel(verdict(1)), calls=5)
    obs = look(blank := blank_world(), overloaded(blank))
    await consulted(mind, obs)
    assert mind.client.prompts == []


def test_provider_status_never_contains_a_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-very-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-also-secret")
    status = provider_status()
    assert "secret" not in str(status)
    assert {p["provider"]: p["ready"] for p in status}["anthropic"] is True


# --- negotiation --------------------------------------------------------------------------------


async def test_loyalty_and_trust_decide_whether_an_offer_is_accepted():
    from expedition.domain import actions as act
    from expedition.domain.models import Goal
    from expedition.engine.registry import execute

    async def answer(loyalty, trust):
        state = blank_world()
        ctx = TurnContext(state)
        boss = add_agent(state, "a")
        worker = add_agent(state, "b", parent="a", generation=1, loyalty=loyalty, ambition=1 - loyalty,
                           generosity=loyalty)
        add_team(ctx, boss, worker)
        worker.memory.trust["a"] = trust
        spec = act.TaskSpec(title="Fight", goal=Goal(kind=G.GATHER, amount=60, resource=R.WOOD), duration=10)
        assert execute(ctx, boss, act.OfferTask(assignee="b", spec=spec))[0]
        decision = await AgentMind().decide(look(state, worker))
        return next(m.answer for m in decision.minor if isinstance(m, act.AnswerTask))

    assert await answer(0.95, 0.9) == "accept"
    assert await answer(0.02, -0.9) in ("reject", "counter")
