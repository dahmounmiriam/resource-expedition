"""Provider-neutral structured completion. The rest of the code only knows this interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


class LLMError(Exception):
    """Any failure to get a usable answer. `retryable` says whether asking again could help."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass
class Completion[T: BaseModel]:
    value: T
    tokens: int


class LLMClient(Protocol):
    provider: str
    model: str

    async def complete[T: BaseModel](self, system: str, prompt: str, schema: type[T], max_tokens: int) -> Completion[T]: ...
