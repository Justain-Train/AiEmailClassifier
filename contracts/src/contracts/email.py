"""Email input and lifecycle (owner: Dev 3). ARCHITECTURE.md §4.1, §4.4."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

EmailStatus = Literal[
    "received", "classified", "investigating", "explaining", "completed", "agent_failed"
]


class EmailInput(BaseModel):
    sender: str | None = None
    """Raw "From" value, may include a display name."""
    receiver: str | None = None
    subject: str = ""
    body: str
    """Plain text. HTML is converted to text by the backend before this point."""
    date: datetime | None = None
