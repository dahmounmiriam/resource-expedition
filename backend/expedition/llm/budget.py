"""Hard limits on model use, checked before every call."""

from __future__ import annotations

from ..domain.rules import MindRules


class Budget:
    def __init__(self, rules: MindRules, calls: int = 0, tokens: int = 0) -> None:
        self.rules = rules
        self.calls = calls
        self.tokens = tokens
        self.failures = 0
        self.paused_until = 0

    def refusal(self, turn: int) -> str | None:
        """Why no call may be made now, or None."""
        if self.calls >= self.rules.max_calls:
            return "the call budget is spent"
        if self.tokens >= self.rules.max_tokens_total:
            return "the token budget is spent"
        if turn < self.paused_until:
            return "paused after repeated failures"
        return None

    def spend(self, tokens: int) -> None:
        self.tokens += tokens

    def start_call(self) -> None:
        self.calls += 1

    def succeeded(self) -> None:
        self.failures = 0

    def failed(self, turn: int, *, fatal: bool = False) -> bool:
        """Record a failure. Returns True when this one trips the breaker."""
        self.failures += 1
        if fatal or self.failures >= self.rules.breaker_threshold:
            self.paused_until = turn + self.rules.breaker_cooldown_turns
            self.failures = 0
            return True
        return False
