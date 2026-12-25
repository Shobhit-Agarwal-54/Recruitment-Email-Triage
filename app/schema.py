"""The shape of one extracted item. Both extractors must return this."""
from typing import Literal

from pydantic import BaseModel, Field

Event = Literal["interview_invite", "action_needed", "reschedule", "withdrawn", "receipt", "other"]

TASK_EVENTS = {"interview_invite", "action_needed", "reschedule"}  # these need something from you


class Item(BaseModel):
    company: str | None = Field(description="Company name, or null if not stated")
    role: str | None = Field(description="Job title, or null if not stated")
    event: Event
    deadline_text: str | None = Field(
        description="The date, time and time zone words copied exactly from the email, or null")
    quote: str = Field(description="The one sentence that proves this item, copied exactly")


class ItemList(BaseModel):
    items: list[Item]
