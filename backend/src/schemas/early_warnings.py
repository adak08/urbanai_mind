"""Early warnings application logic."""

from typing import Annotated
from pydantic import BaseModel, ConfigDict, StringConstraints

class WarningReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]+$")]
