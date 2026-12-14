"""Account oauth application logic."""

from pydantic import BaseModel, Field

class Callback(BaseModel, extra="forbid"):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=128)
    context: str = Field(min_length=1, max_length=2048)
