"""Accounts application logic."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

ReportRole = Literal["citizen", "official", "admin"]


@dataclass(frozen=True)
class ReportAccount:
    id: UUID
    role: ReportRole
    session_id: UUID | None = None
