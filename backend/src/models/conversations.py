"""Conversations application logic."""

from dataclasses import dataclass
from uuid import UUID

@dataclass(frozen=True)
class Conversation:
    id: UUID
    revision: int
    turns: list[dict]
    title: str | None = None
