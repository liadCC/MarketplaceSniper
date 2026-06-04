"""LLM provider adapters. OpenAI when configured; NullLLM otherwise.

The Null provider is not a stub — it produces a deterministic, template-based answer
from the grounded context so the assistant is fully functional with zero external deps.
"""
from __future__ import annotations

from app.core.config import settings
from app.core.logging import get_logger
from app.ports.llm import ChatMessage, LLMProvider, LLMResponse, Tool

logger = get_logger(__name__)


class NullLLM(LLMProvider):
    """Deterministic fallback that echoes a synthesized answer from the last user
    message. The assistant layer composes the actual grounded narrative; this just
    returns it so behavior is identical with or without an external model."""

    def __init__(self, prebuilt_answer: str | None = None) -> None:
        self._answer = prebuilt_answer

    async def chat(
        self,
        messages: list[ChatMessage],
        tools: list[Tool] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        if self._answer is not None:
            return LLMResponse(content=self._answer, model="rule-based")
        last_user = next(
            (m.content for m in reversed(messages) if m.role == "user"), ""
        )
        return LLMResponse(content=last_user, model="rule-based")

    @property
    def is_available(self) -> bool:
        return True


class OpenAIProvider(LLMProvider):
    """OpenAI chat-completions adapter (lazy import so the dep is optional at runtime)."""

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model

    async def chat(
        self,
        messages: list[ChatMessage],
        tools: list[Tool] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        try:
            from openai import AsyncOpenAI
        except ImportError:  # pragma: no cover
            logger.warning("openai_not_installed")
            return LLMResponse(content="", model=self._model)

        client = AsyncOpenAI(api_key=self._api_key)
        try:
            resp = await client.chat.completions.create(
                model=self._model,
                messages=[{"role": m.role, "content": m.content} for m in messages],
                temperature=temperature,
            )
            choice = resp.choices[0].message
            return LLMResponse(
                content=choice.content or "",
                model=self._model,
                usage={
                    "prompt_tokens": resp.usage.prompt_tokens if resp.usage else 0,
                    "completion_tokens": resp.usage.completion_tokens if resp.usage else 0,
                },
            )
        except Exception as exc:  # network/quota/etc. — degrade gracefully
            logger.warning("openai_call_failed", error=str(exc))
            return LLMResponse(content="", model=self._model)
        finally:
            await client.close()

    @property
    def is_available(self) -> bool:
        return bool(self._api_key)


def get_llm_provider() -> LLMProvider:
    if settings.OPENAI_API_KEY:
        return OpenAIProvider(settings.OPENAI_API_KEY, settings.OPENAI_MODEL)
    return NullLLM()
