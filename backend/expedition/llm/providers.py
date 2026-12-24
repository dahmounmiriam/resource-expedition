"""Adapters for each provider. Credentials come from the server's environment and never leave it."""

from __future__ import annotations

import os
from pathlib import Path

import anthropic
import openai
from pydantic import BaseModel, ValidationError

from .base import Completion, LLMClient, LLMError

DEFAULT_MODELS = {"anthropic": "claude-opus-5-6", "openai": "gpt-5-mini", "ollama": "qwen2.5vl:7b"}

# Models whose declined requests the API can re-run on another model.
_FALLBACK_FAMILIES = ("claude-opus-5", "claude-fable-5", "claude-sonnet-5-")


class AnthropicClient:
    provider = "anthropic"

    def __init__(self, model: str, timeout: float, effort: str = "low") -> None:
        self.model = model
        self.effort = effort
        self._client = anthropic.AsyncAnthropic(timeout=timeout, max_retries=1)

    async def complete[T: BaseModel](self, system: str, prompt: str, schema: type[T], max_tokens: int) -> Completion[T]:
        extra: dict = {}
        if self.model.startswith(_FALLBACK_FAMILIES):
            extra = {"fallbacks": "default", "betas": ["server-side-fallback-2026-07-01"]}
        try:
            response = await self._client.beta.messages.parse(
                model=self.model,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": self.effort},
                output_format=schema,
                **extra,
            )
        except ValidationError as error:
            raise LLMError(f"answer did not match the schema ({error.error_count()} problems)") from error
        except ValueError as error:
            raise LLMError("answer was not valid JSON") from error
        except anthropic.AuthenticationError as error:
            raise LLMError("Anthropic credentials were rejected", retryable=False) from error
        except anthropic.NotFoundError as error:
            raise LLMError(f"unknown model {self.model}", retryable=False) from error
        except anthropic.RateLimitError as error:
            raise LLMError("rate limited", retryable=False) from error
        except anthropic.APITimeoutError as error:
            raise LLMError("timed out") from error
        except anthropic.APIStatusError as error:
            raise LLMError(f"API error {error.status_code}", retryable=error.status_code >= 500) from error
        except anthropic.APIConnectionError as error:
            raise LLMError("could not reach the API") from error
        except anthropic.AnthropicError as error:  # for example, no credentials found
            raise LLMError(type(error).__name__, retryable=False) from error
        if response.stop_reason != "end_turn" or response.parsed_output is None:
            raise LLMError(f"no usable answer ({response.stop_reason})")
        usage = response.usage
        return Completion(response.parsed_output, usage.input_tokens + usage.output_tokens)


class OpenAICompatibleClient:
    """OpenAI itself, or any server that speaks its API, such as Ollama, vLLM or LM Studio."""

    def __init__(self, provider: str, model: str, timeout: float, base_url: str | None, api_key: str | None) -> None:
        self.provider = provider
        self.model = model
        self._client = openai.AsyncOpenAI(base_url=base_url, api_key=api_key or "missing", timeout=timeout,
                                          max_retries=1 if provider == "openai" else 0)

    async def complete[T: BaseModel](self, system: str, prompt: str, schema: type[T], max_tokens: int) -> Completion[T]:
        limit = {"max_completion_tokens": max_tokens} if self.provider == "openai" else {"max_tokens": max_tokens}
        try:
            response = await self._client.chat.completions.parse(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                response_format=schema,
                **limit,
            )
        except ValidationError as error:
            raise LLMError(f"answer did not match the schema ({error.error_count()} problems)") from error
        except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError) as error:
            raise LLMError(type(error).__name__) from error
        except openai.AuthenticationError as error:
            raise LLMError(f"{self.provider} credentials were rejected", retryable=False) from error
        except openai.NotFoundError as error:
            raise LLMError(f"unknown model {self.model}", retryable=False) from error
        except openai.RateLimitError as error:
            raise LLMError("rate limited", retryable=False) from error
        except openai.APITimeoutError as error:
            raise LLMError("timed out") from error
        except openai.APIStatusError as error:
            raise LLMError(f"API error {error.status_code}", retryable=error.status_code >= 500) from error
        except openai.OpenAIError as error:
            raise LLMError(f"could not reach {self.provider} ({type(error).__name__})") from error
        message = response.choices[0].message
        if message.parsed is None:
            raise LLMError("no usable answer")
        return Completion(message.parsed, response.usage.total_tokens if response.usage else 0)


def create_client(provider: str, model: str | None, timeout: float) -> LLMClient | None:
    """Build the configured client, or None for the built-in reasoner."""
    chosen = model or DEFAULT_MODELS.get(provider, "")
    match provider:
        case "mock":
            return None
        case "anthropic":
            return AnthropicClient(chosen, timeout, os.getenv("LLM_EFFORT", "low"))
        case "openai":
            return OpenAICompatibleClient("openai", chosen, timeout, os.getenv("OPENAI_BASE_URL"),
                                          os.getenv("OPENAI_API_KEY"))
        case "ollama":
            base = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
            return OpenAICompatibleClient("ollama", chosen, timeout, f"{base}/v1", "ollama")
    raise ValueError(f"unknown provider {provider}")


def provider_status() -> list[dict]:
    """What the dashboard may know: names and whether credentials exist, never the credentials."""
    signed_in = (Path.home() / ".config" / "anthropic").exists()
    return [
        {"provider": "mock", "label": "Built-in reasoner", "ready": True, "default_model": None,
         "note": "Runs offline, no key needed"},
        {"provider": "anthropic", "label": "Claude", "default_model": DEFAULT_MODELS["anthropic"],
         "ready": bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN") or signed_in),
         "note": "Needs ANTHROPIC_API_KEY or a Console sign-in on the server"},
        {"provider": "openai", "label": "OpenAI", "default_model": DEFAULT_MODELS["openai"],
         "ready": bool(os.getenv("OPENAI_API_KEY")), "note": "Needs OPENAI_API_KEY on the server"},
        {"provider": "ollama", "label": "Ollama (local)", "default_model": DEFAULT_MODELS["ollama"], "ready": True,
         "note": "Needs Ollama running on this machine"},
    ]
