"""The reasoning loop every agent runs, as a LangGraph state graph.

    appraise -> staff -> weigh -+-> instinct ---------------------> END
                                |
                                +-> consult -> accepted ----------> END
                                       ^  |
                                       |  +-> unusable, try again
                                       +--+-> gave up -> instinct -> END

One compiled graph serves every agent, including those created mid-game, because
everything that makes an agent itself arrives in the observation. The graph knows
nothing about recursion or population: those belong to the lifecycle manager.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..domain.actions import Decision
from ..domain.observation import Observation, Outcome, Reflection
from ..domain.rules import MindRules
from ..llm.base import LLMClient, LLMError
from ..llm.budget import Budget
from . import consult
from .options import Choice, choices
from .reasoner import commit, reflect
from .situation import Situation
from .staffing import StaffingPlan, assess

log = logging.getLogger("expedition.mind")


class Thinking(TypedDict, total=False):
    obs: Observation
    situation: Situation
    staffing: StaffingPlan
    options: list[Choice]
    use_model: bool
    attempts: int
    complaint: str | None
    decision: Decision | None


@dataclass
class MindReport:
    """What the reasoning layer used during a turn, for the engine to record."""

    calls: int = 0
    tokens: int = 0
    notes: list[tuple[str | None, str]] = field(default_factory=list)


class AgentMind:
    def __init__(self, rules: MindRules | None = None, client: LLMClient | None = None, calls: int = 0,
                 tokens: int = 0) -> None:
        self.rules = rules or MindRules()
        self.client = client
        self.budget = Budget(self.rules, calls, tokens)
        self._gate = asyncio.Semaphore(self.rules.concurrency)
        self._chosen: set[str] = set()
        self._last_consulted: dict[str, int] = {}
        self._report = MindReport()
        self._graph = self._build()

    # --- engine interface -----------------------------------------------------------

    def begin_turn(self, observations: dict[str, Observation]) -> None:
        """Decide who gets to consult the model this turn: those with the most at stake."""
        self._chosen = set()
        if self.client is None or not observations:
            return
        turn = next(iter(observations.values())).turn
        if self.budget.refusal(turn):
            return

        def stake(obs: Observation) -> tuple[float, str]:
            offers = len(obs.invites) + len(obs.alliance_proposals) + len(obs.trades)
            offers += sum(1 for t in obs.my_tasks if t.status == "offered")
            waited = min(10, obs.turn - self._last_consulted.get(obs.me.id, obs.turn - 10))
            newborn = 4 if obs.turn - obs.me.created_turn <= 1 else 0
            return (waited + 2 * offers + newborn + 3 * obs.leads_team + 2 * obs.limits.allowed, obs.me.id)

        ranked = sorted(observations.values(), key=stake, reverse=True)
        allowance = min(self.rules.llm_agents_per_turn, self.rules.max_calls - self.budget.calls)
        self._chosen = {o.me.id for o in ranked[:allowance]}

    async def decide(self, obs: Observation) -> Decision:
        start: Thinking = {"obs": obs, "attempts": 0, "complaint": None, "decision": None,
                           "use_model": obs.me.id in self._chosen}
        result = await self._graph.ainvoke(start)
        return result["decision"]

    def reflect(self, obs: Observation, outcome: Outcome) -> Reflection:
        return reflect(obs, outcome)

    def end_turn(self) -> MindReport:
        report, self._report = self._report, MindReport()
        return report

    # --- the graph --------------------------------------------------------------------

    def _build(self) -> Any:
        graph = StateGraph(Thinking)
        graph.add_node("appraise", self._appraise)
        graph.add_node("staff", self._staff)
        graph.add_node("weigh", self._weigh)
        graph.add_node("consult", self._consult)
        graph.add_node("instinct", self._instinct)
        graph.add_edge(START, "appraise")
        graph.add_edge("appraise", "staff")
        graph.add_edge("staff", "weigh")
        graph.add_conditional_edges("weigh", lambda t: "consult" if t["use_model"] else "instinct",
                                    ["consult", "instinct"])
        graph.add_conditional_edges("consult", self._after_consulting, ["consult", "instinct", END])
        graph.add_edge("instinct", END)
        return graph.compile()

    async def _appraise(self, t: Thinking) -> Thinking:
        return {"situation": Situation(t["obs"])}

    async def _staff(self, t: Thinking) -> Thinking:
        return {"staffing": assess(t["situation"])}

    async def _weigh(self, t: Thinking) -> Thinking:
        ranked = choices(t["situation"], t["staffing"])
        return {"options": consult.menu(t["situation"], t["staffing"], ranked) if t["use_model"] else ranked}

    async def _instinct(self, t: Thinking) -> Thinking:
        options = [c for c in t["options"] if c.label != consult.CREATE]
        return {"decision": commit(t["situation"], t["staffing"], options)}

    async def _consult(self, t: Thinking) -> Thinking:
        assert self.client is not None
        s, obs = t["situation"], t["obs"]
        attempts = t["attempts"] + 1
        async with self._gate:
            refusal = self.budget.refusal(obs.turn)
            if refusal:
                return {"attempts": self.rules.max_attempts, "complaint": refusal}
            self.budget.start_call()
            self._report.calls += 1
            try:
                answer = await asyncio.wait_for(
                    self.client.complete(consult.SYSTEM, consult.brief(s, t["staffing"], t["options"], t["complaint"]),
                                         consult.Verdict, self.rules.max_output_tokens),
                    self.rules.timeout_seconds,
                )
                self.budget.spend(answer.tokens)
                self._report.tokens += answer.tokens
                decision = consult.apply(s, t["staffing"], t["options"], answer.value,
                                         f"{self.client.provider}:{self.client.model}")
            except (LLMError, consult.BadVerdict, TimeoutError) as error:
                reason = str(error) or "timed out"
                fatal = isinstance(error, LLMError) and not error.retryable
                tripped = self.budget.failed(obs.turn, fatal=fatal)
                log.warning("model consultation failed", extra={"agent": obs.me.id, "reason": reason})
                self._report.notes.append((obs.me.id, f"{obs.me.name} got no usable advice: {reason}"))
                if tripped:
                    self._report.notes.append(
                        (None, f"Model use is paused until turn {self.budget.paused_until}: {reason}"))
                return {"attempts": self.rules.max_attempts if fatal or tripped else attempts, "complaint": reason}
        self.budget.succeeded()
        self._last_consulted[obs.me.id] = obs.turn
        return {"attempts": attempts, "decision": decision}

    def _after_consulting(self, t: Thinking) -> str:
        if t["decision"] is not None:
            return END
        return "consult" if t["attempts"] < self.rules.max_attempts else "instinct"

