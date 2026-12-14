"""Copilot application logic."""

from typing import Annotated
from fastapi import Header

SessionHeader = Annotated[str | None, Header(alias="X-Copilot-Session", pattern=r"^[A-Za-z0-9_-]{43}$")]
