"""Task queue port — scheduling plane abstraction (ADR-0001).

Keeps the scheduler decoupled from arq specifically, so the queue can be swapped
(arq today; Celery/TaskIQ possible) without touching scheduling logic. The hot-path
pipeline does NOT use this — it uses Redis Streams directly for low latency.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class TaskQueue(ABC):
    @abstractmethod
    async def enqueue(self, task_name: str, *args: Any, **kwargs: Any) -> str | None:
        """Enqueue a job by name; returns a job id (or None if deferred/coalesced)."""
        raise NotImplementedError

    @abstractmethod
    async def aclose(self) -> None:
        raise NotImplementedError
