from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Email(StrictModel):
    id: str = Field(min_length=1, max_length=200)
    sender: str = Field(min_length=3, max_length=320)
    subject: str = Field(max_length=1000)
    body: str = Field(max_length=50000)
    received_at: AwareDatetime
    sender_authenticated: bool = False
    trusted_route: Literal["accounts", "no_reply"] | None = None

    @model_validator(mode="after")
    def safe_address(self):
        if any(c in self.sender for c in "\r\n<> ") or self.sender.count("@") != 1:
            raise ValueError("sender must be a single mailbox address")
        return self


class Ticket(StrictModel):
    id: str = Field(pattern=r"^SR-[0-9]{5}$")
    status: Literal["scheduled", "waiting_part", "open", "closed"]
    customer_email: str
    updated_at: AwareDatetime
    slot_start: AwareDatetime | None = None
    slot_end: AwareDatetime | None = None

    def fact(self, field: str) -> str:
        value = getattr(self, field)
        return value.isoformat() if isinstance(value, datetime) else str(value)


class Fact(StrictModel):
    ticket_id: str = Field(pattern=r"^SR-[0-9]{5}$")
    field: Literal["status", "slot_start", "slot_end"]
    value: str


class Analysis(StrictModel):
    intent: Literal["ticket_status", "supplier_invoice", "spam", "other"]
    language: Literal["English", "Hinglish", "Hindi", "other"]
    risks: list[
        Literal[
            "legal", "safety", "misconduct", "refund", "cancellation", "personal_data"
        ]
    ]
    reply: str = Field(max_length=6000)
    facts: list[Fact] = Field(max_length=30)


def status_reply(ticket: Ticket, language: str) -> str:
    if ticket.status == "scheduled" and ticket.slot_start and ticket.slot_end:
        start, end = (
            dt.strftime("%d %b %Y at %H:%M UTC%z")
            for dt in (ticket.slot_start, ticket.slot_end)
        )
        if language == "Hinglish":
            return f"Aapka ticket {ticket.id} scheduled hai: {start} se {end} tak."
        return f"Your ticket {ticket.id} is scheduled from {start} to {end}."
    if ticket.status == "waiting_part":
        if language == "Hinglish":
            return f"Aapka ticket {ticket.id} part ka wait kar raha hai. Abhi koi confirmed date nahi hai."
        return f"Your ticket {ticket.id} is waiting for a part. There is no confirmed date yet."
    return ""
