"""LLM provider port — pluggable AI backend for the assistant.

The assistant is *grounded*: it calls our own tools (get_fair_price, get_scam_analysis)
and the LLM only narrates structured results (see ARCHITECTURE §1.9). This port keeps
the vendor (OpenAI/Anthropic/local) swappable; a NullLLM provides a template-based
fallback when no key is configured.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable


@dataclass(slots=True)
class Tool:
    """A function the LLM may call. ``handler`` executes server-side, grounded in our data."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema
    handler: Callable[..., Awaitable[dict[str, Any]]]


@dataclass(slots=True)
class ChatMessage:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str


@dataclass(slots=True)
class LLMResponse:
    content: str
    tool_calls: list[dict] = field(default_factory=list)
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)


class LLMProvider(ABC):
    """Minimal chat+tool-calling interface."""

    @abstractmethod
    async def chat(
        self,
        messages: list[ChatMessage],
        tools: list[Tool] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        raise NotImplementedError

    @property
    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError
