"""The turn loop.

perceive -> decide (concurrently, on frozen observations) -> resolve -> reflect -> settle

Every agent decides against the same moment in time, then the engine resolves all
decisions in a seeded order. Slow or failing minds can only cost an agent its own
turn, never the simulation.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Protocol

from ..domain.actions import Decision, Gather, Rest
from ..domain.enums import AgentState, Capability, EventType, GameStatus, GoalKind, TaskStatus
from ..domain.enums import Outcome as GameOutcome
from ..domain.models import Agent, Episode, GameEvent, GameState, Goal, Objective, Task, TurnStats, distance
from ..domain.observation import Observation, Outcome, Reflection
from ..domain.rules import Rules
from . import analytics, environment, geography, lifecycle, physical, social, teams  # noqa: F401 (registers actions)
from .context import TurnContext, rng_for
from .perception import Perception, coalition_stock, readiness, sense
from .registry import execute
from .work import close_task

log = logging.getLogger("expedition.engine")

MAX_EPISODES = 40
# Physical actions resolve in this order; movement comes last so agents act where they stood.
PHASES = ["guard", "attack", "spawn", "found", "gather", "build", "work_site", "raid", "move", "rest", "retire"]


class MindReport(Protocol):
    calls: int
    tokens: int
    notes: list[tuple[str | None, str]]


class Mind(Protocol):
    """Anything that can turn an observation into a decision."""

    def begin_turn(self, observations: dict[str, Observation]) -> None: ...

    async def decide(self, obs: Observation) -> Decision: ...

    def reflect(self, obs: Observation, outcome: Outcome) -> Reflection: ...

    def end_turn(self) -> MindReport: ...


@dataclass
class TurnResult:
    turn: int
    events: list[GameEvent] = field(default_factory=list)
    stats: TurnStats | None = None


FOUNDER_GOALS = {
    Capability.SCOUTING: ("Chart the unknown land", Goal(kind=GoalKind.EXPLORE, amount=140)),
    Capability.BUILDING: ("Raise a lasting settlement", Goal(kind=GoalKind.BUILD, amount=45)),
    Capability.GATHERING: ("Bring home a fortune in materials", Goal(kind=GoalKind.GATHER, amount=120)),
    Capability.STRATEGY: ("Lead others to great works", Goal(kind=GoalKind.LEAD, amount=8)),
    Capability.COMBAT: ("Keep the expedition safe", Goal(kind=GoalKind.DEFEND, amount=60)),
    Capability.DIPLOMACY: ("Bind rivals with agreements", Goal(kind=GoalKind.DIPLOMACY, amount=3)),
}


def new_game(game_id: str, name: str, seed: int, rules: Rules | None = None) -> tuple[GameState, list[GameEvent]]:
    """Generate the world and land the founders. Nothing is decided for them beyond that."""
    state = GameState(id=game_id, name=name, seed=seed, rules=(rules or Rules()).model_copy(deep=True))
    ctx = TurnContext(state)
    rng = rng_for(seed, 0, "world")
    landing = geography.generate(state, rng)
    for spec in state.rules.founders:
        spot = geography.open_tile(state, rng, landing, 0, 2) or landing
        agent = lifecycle.land_founder(ctx, spec, spot, rng, "stepped ashore")
        best = max(agent.skills, key=lambda c: (agent.skills[c], c)) if agent.skills else Capability.GATHERING
        title, goal = FOUNDER_GOALS[best]
        agent.objectives.append(Objective(id=state.next_id("o"), title=title, goal=goal.model_copy(), priority=0.6,
                                          origin="founding"))
    founders = list(state.agents.values())
    for one in founders:
        for other in founders:
            if one is not other:
                one.memory.trust[other.id] = round(rng.uniform(0.05, 0.4), 2)
        sense(ctx, one)
    ctx.emit(EventType.STAGE, f"The expedition begins. First goal: {state.rules.stages[0].name}.", stage=0)
    return state, ctx.events


class Engine:
    def __init__(self, mind: Mind, decision_timeout: float = 120.0) -> None:
        self.mind = mind
        self.decision_timeout = decision_timeout

    async def step(self, state: GameState) -> TurnResult:
        if state.status == GameStatus.FINISHED:
            return TurnResult(state.turn)
        state.turn += 1
        ctx = TurnContext(state)
        environment.begin_turn(ctx)
        for agent in state.living():
            sense(ctx, agent)
            self._absorb_messages(agent)

        observations = self._observe(ctx)
        self.mind.begin_turn(observations)
        decisions = await self._decide(ctx, observations)
        outcomes = self._resolve(ctx, decisions)
        environment.strike(ctx)
        self._reflect(ctx, observations, decisions, outcomes)
        report = self.mind.end_turn()
        state.llm_calls += report.calls
        state.llm_tokens += report.tokens
        for agent_id, note in report.notes:
            ctx.emit(EventType.LLM, note, agent_id)
        self._settle(ctx)
        self._judge(ctx)

        stats = analytics.measure(ctx)
        state.history.append(stats)
        return TurnResult(state.turn, ctx.events, stats)

    # --- perceive -----------------------------------------------------------------

    @staticmethod
    def _absorb_messages(agent: Agent) -> None:
        """Intel in the inbox becomes belief; newer sightings win."""
        for message in agent.inbox:
            for belief in message.intel:
                known = agent.memory.nodes.get(belief.id)
                if known is None or known.seen_turn < belief.seen_turn:
                    agent.memory.nodes[belief.id] = belief.model_copy()
            if message.charts:
                agent.memory.known_map = format(int(agent.memory.known_map, 16) | int(message.charts, 16), "x")

    @staticmethod
    def _observe(ctx: TurnContext) -> dict[str, Observation]:
        view = Perception(ctx.state)
        observations = {}
        for agent in view.alive:
            lifecycle.transition(agent, AgentState.PLANNING, ctx.state.turn)
            observations[agent.id] = view.observe(agent)
            agent.inbox = []
        return observations

    # --- decide ----------------------------------------------------------------------

    async def _decide(self, ctx: TurnContext, observations: dict[str, Observation]) -> dict[str, Decision]:
        async def one(agent_id: str, obs: Observation) -> tuple[str, Decision, str | None]:
            try:
                return agent_id, await asyncio.wait_for(self.mind.decide(obs), self.decision_timeout), None
            except Exception as error:  # a broken mind must not stop the others
                log.exception("mind failed", extra={"agent": agent_id})
                return agent_id, Decision(primary=Rest(), thought="I could not think clearly."), type(error).__name__

        results = await asyncio.gather(*(one(i, o) for i, o in observations.items()))
        decisions = {}
        for agent_id, decision, error in results:
            decisions[agent_id] = decision
            if error:
                ctx.emit(EventType.LLM, f"{ctx.name(agent_id)} failed to decide ({error}) and rested", agent_id,
                         error=error)
        return decisions

    # --- resolve -----------------------------------------------------------------------

    def _resolve(self, ctx: TurnContext, decisions: dict[str, Decision]) -> dict[str, Outcome]:
        state = ctx.state
        order = sorted(decisions)
        ctx.rng("initiative").shuffle(order)
        outcomes: dict[str, Outcome] = {}
        for agent_id in order:
            agent, decision = state.agents[agent_id], decisions[agent_id]
            lifecycle.transition(agent, AgentState.EXECUTING, state.turn)
            agent.thought = decision.thought
            agent.intent = decision.intent
            outcomes[agent_id] = Outcome(turn=state.turn, action=decision.primary.type, ok=True, detail="")
            self._announce(ctx, agent, decision)
            for objective in decision.new_objectives[:2]:
                if sum(1 for o in agent.objectives if o.status == "open") < 4:
                    agent.objectives.append(objective.model_copy(update={
                        "id": state.next_id("o"), "progress": 0, "status": "open", "created_turn": state.turn}))
            for objective in agent.objectives:
                if objective.id in decision.drop_objectives and objective.status == "open":
                    objective.status = "dropped"

        for agent_id in order:
            for action in decisions[agent_id].minor[: ctx.rules.social.minor_actions_per_turn]:
                ok, detail = execute(ctx, state.agents[agent_id], action)
                if not ok:
                    outcomes[agent_id].rejections.append(f"{action.type}: {detail}")

        by_phase: dict[str, list[str]] = defaultdict(list)
        for agent_id in order:
            by_phase[decisions[agent_id].primary.type].append(agent_id)
        for phase in PHASES:
            crowd = by_phase[phase]
            if phase == "gather":
                crowd = self._share_nodes(ctx, crowd, decisions, outcomes)
            for agent_id in crowd:
                agent = state.agents[agent_id]
                ok, detail = execute(ctx, agent, decisions[agent_id].primary)
                outcomes[agent_id].ok, outcomes[agent_id].detail = ok, detail
                agent.last_action = f"{phase.replace('_', ' ')}: {detail}"
        return outcomes

    @staticmethod
    def _announce(ctx: TurnContext, agent: Agent, decision: Decision) -> None:
        ctx.emit(EventType.DECISION, decision.thought or f"{agent.name} chose to {decision.primary.type}", agent.id,
                 team=agent.team_id, action=decision.primary.type, source=decision.source,
                 options=[o.model_dump() for o in decision.options[:5]],
                 staffing=decision.staffing.model_dump(mode="json") if decision.staffing else None)

    @staticmethod
    def _share_nodes(ctx: TurnContext, crowd: list[str], decisions: dict[str, Decision],
                     outcomes: dict[str, Outcome]) -> list[str]:
        """Only a few agents can work one node per turn. The more skilled get there first."""
        state, slots = ctx.state, ctx.rules.economy.node_slots
        claims: dict[str, list[str]] = defaultdict(list)
        for agent_id in crowd:
            action = decisions[agent_id].primary
            assert isinstance(action, Gather)
            node = state.nodes.get(action.node_id)
            if node and state.agents[agent_id].alive and distance(node.pos, state.agents[agent_id].pos) <= 1:
                claims[action.node_id].append(agent_id)
        losers: set[str] = set()
        for node_id, claimants in claims.items():
            if len(claimants) <= slots:
                continue
            rng = ctx.rng(f"claim/{node_id}")
            ranked = sorted(claimants, key=lambda i: -(state.agents[i].skill(Capability.GATHERING) + rng.random() * 0.4))
            winners, out = ranked[:slots], ranked[slots:]
            node = state.nodes[node_id]
            for loser in out:
                losers.add(loser)
                rival = state.agents[winners[0]]
                outcomes[loser].ok = False
                outcomes[loser].detail = f"crowded out at the {node.kind.value}"
                state.agents[loser].last_action = outcomes[loser].detail
                same = state.org_of(rival) is not None and state.org_of(rival) == state.org_of(state.agents[loser])
                ctx.emit(EventType.CONFLICT, f"{rival.name} beat {ctx.name(loser)} to the {node.kind.value} at "
                         f"{node.pos}", rival.id, loser, node=node_id, internal=same)
                if not same:
                    ctx.feel(loser, "crowded_out", f"{rival.name} took my place at the {node.kind.value}", rival.id, -0.3)
        return [i for i in crowd if i not in losers]

    # --- reflect ------------------------------------------------------------------------

    def _reflect(self, ctx: TurnContext, observations: dict[str, Observation], decisions: dict[str, Decision],
                 outcomes: dict[str, Outcome]) -> None:
        state = ctx.state
        for agent_id, obs in observations.items():
            agent = state.agents[agent_id]
            if not agent.alive:
                continue
            lifecycle.transition(agent, AgentState.EVALUATING, state.turn)
            outcome = outcomes[agent_id]
            outcome.experiences = ctx.experiences.get(agent_id, [])
            outcome.score_gain = round(ctx.scores[agent_id], 2)
            try:
                reflection = self.mind.reflect(obs, outcome)
            except Exception:
                log.exception("reflection failed", extra={"agent": agent_id})
                reflection = Reflection()
            for other, change in reflection.trust.items():
                if other in state.agents and other != agent_id:
                    current = agent.memory.trust.get(other, 0)
                    agent.memory.trust[other] = round(max(-1, min(1, current + change)), 3)
            lessons = agent.memory.lessons
            lessons.delegation = round(max(0.3, min(1.8, lessons.delegation + reflection.delegation)), 3)
            for kind, text, salience in reflection.episodes:
                agent.memory.episodes.append(Episode(turn=state.turn, kind=kind, text=text[:200], salience=salience))
            if decisions[agent_id].remember:
                agent.memory.episodes.append(
                    Episode(turn=state.turn, kind="note", text=decisions[agent_id].remember or "", salience=0.6))
            if len(agent.memory.episodes) > MAX_EPISODES:
                # Forget what is both old and unremarkable.
                keep = sorted(agent.memory.episodes, key=lambda e: e.salience - 0.015 * (state.turn - e.turn))
                forgotten = {id(e) for e in keep[: len(keep) - MAX_EPISODES]}
                agent.memory.episodes = [e for e in agent.memory.episodes if id(e) not in forgotten]
            idle = outcome.score_gain <= 0 and outcome.action in ("rest", "move")
            agent.metrics.idle_turns = agent.metrics.idle_turns + 1 if idle else 0
            lifecycle.transition(agent, AgentState.ACTIVE, state.turn)

    # --- settle ---------------------------------------------------------------------------

    def _settle(self, ctx: TurnContext) -> None:
        state, rules = ctx.state, ctx.rules
        burn = rules.economy.upkeep * max([e.magnitude for e in state.effects if e.kind == "winter"], default=1)
        for agent in state.living():
            agent.energy = round(max(0, agent.energy - burn), 2)
            agent.starving = agent.starving + 1 if agent.energy <= 0 else 0
            age = state.turn - agent.created_turn
            if agent.starving >= rules.termination.starvation_turns:
                lifecycle.end(ctx, agent, AgentState.FAILED, "ran out of energy")
            elif rules.termination.max_age and age >= rules.termination.max_age:
                lifecycle.end(ctx, agent, AgentState.COMPLETED, "reached the end of its service")
            elif agent.team_id is None and agent.metrics.idle_turns >= rules.termination.max_idle_turns:
                lifecycle.end(ctx, agent, AgentState.TERMINATED, "idle for too long")

        patience = rules.social.offer_expiry_turns
        for task in list(state.tasks.values()):
            if task.status in (TaskStatus.OFFERED, TaskStatus.COUNTERED) and state.turn - task.created_turn > patience + 1:
                close_task(ctx, task, TaskStatus.CANCELLED, "nobody followed up")
            elif task.status == TaskStatus.ACTIVE and state.turn > task.deadline:
                close_task(ctx, task, TaskStatus.FAILED, "the deadline passed")
        self._prune_tasks(state)
        for pool in (state.invites, state.trades, state.proposals):
            for key in [k for k, offer in pool.items() if offer.expires < state.turn]:
                del pool[key]
        teams.tidy(ctx)

        for agent in state.living():
            agent.metrics.recent_scores = [*agent.metrics.recent_scores, round(ctx.scores[agent.id], 2)][-10:]
        for team in state.teams.values():
            if team.active:
                team.recent_scores = [*team.recent_scores, round(ctx.scores[team.id], 2)][-10:]

    @staticmethod
    def _prune_tasks(state: GameState) -> None:
        """Closed tasks are in the event log; keep recent ones for the inspector, totals in the counters."""
        old: list[Task] = [t for t in state.tasks.values() if t.closed_turn is not None and state.turn - t.closed_turn > 30]
        for task in old:
            state.counters["tasks_archived"] = state.counters.get("tasks_archived", 0) + 1
            if task.status == TaskStatus.COMPLETED:
                state.counters["tasks_archived_ok"] = state.counters.get("tasks_archived_ok", 0) + 1
            del state.tasks[task.id]

    # --- judge ------------------------------------------------------------------------------

    @staticmethod
    def _judge(ctx: TurnContext) -> None:
        """Check the shared goal. Any coalition can meet it, and the last stage ends the game."""
        state, rules = ctx.state, ctx.rules
        if not state.living():
            state.status, state.outcome = GameStatus.FINISHED, GameOutcome.COLLAPSE
            ctx.emit(EventType.GAME_OVER, "The expedition has collapsed. Nobody is left.", outcome=state.outcome)
            return
        stage = state.current_stage()
        ready = []
        for org in state.organizations():
            stock, level = coalition_stock(state, org.id)
            if readiness(stage, stock, level) >= 1:
                ready.append(org.id)
        if ready:
            coalition = sorted(set(ready))
            final = state.stage + 1 >= len(rules.stages)
            bonus = rules.scoring.victory_bonus if final else rules.scoring.stage_bonus
            members = [a for org_id in coalition for a in state.org_members(org_id)]
            for member in members:
                ctx.score(member, bonus / max(1, len(members)), share=False)
            names = " and ".join(state.teams[i].name for i in coalition)
            ctx.emit(EventType.STAGE, f"{names} completed “{stage.name}”.", team=coalition[0], stage=state.stage,
                     coalition=coalition)
            if final:
                state.status, state.outcome, state.winners = GameStatus.FINISHED, GameOutcome.VICTORY, coalition
                ctx.emit(EventType.GAME_OVER, f"{names} fulfilled the expedition's goal on turn {state.turn}.",
                         team=coalition[0], outcome=state.outcome, winners=coalition)
                return
            state.stage += 1
            state.demand = {}  # event-driven changes apply to the goal they hit, not to later ones
            ctx.emit(EventType.STAGE, f"New goal: {rules.stages[state.stage].name}. "
                     f"{rules.stages[state.stage].description}".strip(), stage=state.stage)
        if state.turn >= rules.max_turns:
            state.status, state.outcome = GameStatus.FINISHED, GameOutcome.TIMEOUT
            ctx.emit(EventType.GAME_OVER, "Time has run out before the goal was met.", outcome=state.outcome)
