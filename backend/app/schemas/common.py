"""Shared schema base + pagination.

API payloads use camelCase (matches the TS frontend) while Python stays snake_case,
via an alias generator. ``populate_by_name`` lets us construct models with either form.
"""
from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class CamelModel(BaseModel):
    """Base schema: serialize to camelCase, read from ORM attributes."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class Page(CamelModel, Generic[T]):
    """Generic paginated envelope."""

    items: list[T]
    total: int
    page: int
    page_size: int
    has_more: bool
