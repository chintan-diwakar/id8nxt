import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .models import Analysis, Email, Ticket, status_reply

TICKET = re.compile(r"(?<![\w-])sr[- ]([0-9]{1,9})(?![\w-]|\.[0-9])", re.IGNORECASE)
NUMBERS = re.compile(r"(?<!\d)\+?\d(?:[\s().+/-]*\d){9,}(?!\d)")
MAILBOX = re.compile(r"[\w.+-]+@[\w.-]+\.[\w-]+")
RISKS = {
    "legal": r"\b(lawyer|legal|court|sue|lawsuit|police)\b|कानून|वकील",
    "safety": r"\b(fire|shock|injur\w*|unsafe|danger\w*|burn\w*|smoke|gas leak)\b|आग|खतरा",
    "misconduct": r"\b(rude|harass\w*|misbehav\w*|abuse|technician hit|staff complaint)\b|बदतमीज़",
    "refund": r"\b(refund\w*|money back|paise wapas)\b|पैसे वापस",
    "cancellation": r"\b(cancel\w*|reschedul\w*)\b|रद्द",
    "personal_data": r"\b(aadhaar|aadhar|phone|mobile|card|personal data|address|passport)\b|आधार",
}
SAFE_STATUS = {
    "what is the status of ticket",
    "what is the status of ticket?",
    "status ticket",
    "status ticket?",
    "ticket status",
    "ticket status?",
    "please share the status of ticket",
    "please share the status of ticket?",
    "ticket ka status kya hai",
    "ticket ka status kya hai?",
    "ticket ka update please",
    "ticket ka update please?",
}
BUSINESS_TZ = ZoneInfo("Asia/Kolkata")
MAX_AGE = timedelta(hours=24)


def normalized(text: str) -> str:
    return "".join(
        str(unicodedata.decimal(c)) if c.isdecimal() else c
        for c in unicodedata.normalize("NFKC", text)
    )


def redact(text: str) -> str:
    return MAILBOX.sub(
        "[REDACTED_EMAIL]", NUMBERS.sub("[REDACTED_NUMBER]", normalized(text))
    )


def ticket_ids(text: str) -> list[str]:
    return list(dict.fromkeys(f"SR-{m}" for m in TICKET.findall(normalized(text))))


def prepare(email: Email, tickets: dict[str, Ticket], now: datetime) -> dict:
    found = []
    for tid in ticket_ids(email.subject + "\n" + email.body):
        if (
            tid in tickets
            and email.sender_authenticated
            and email.sender.casefold() == tickets[tid].customer_email.casefold()
        ):
            ticket = tickets[tid]
            found.append(
                {
                    "id": tid,
                    "status": ticket.status,
                    "slot_start": ticket.fact("slot_start"),
                    "slot_end": ticket.fact("slot_end"),
                    "age_seconds": (now - ticket.updated_at).total_seconds(),
                    "allowed_replies": {
                        lang: status_reply(ticket, lang)
                        for lang in ("English", "Hinglish")
                    },
                }
            )
    return {
        "subject": redact(email.subject),
        "body": redact(email.body),
        "tickets": found,
    }


def fact_errors(analysis: Analysis, tickets: dict[str, Ticket]) -> list[str]:
    errors = []
    for fact in analysis.facts:
        ticket = tickets.get(fact.ticket_id)
        if (
            ticket is None
            or getattr(ticket, fact.field) is None
            or ticket.fact(fact.field) != fact.value
        ):
            errors.append("fact_mismatch")
    # shortcut: arbitrary prose cannot be proven factual, require a supplied template before automation.
    templates = [status_reply(t, analysis.language) for t in tickets.values()]
    if analysis.reply not in [t for t in templates if t]:
        errors.append("noncanonical_draft")
    return list(dict.fromkeys(errors))


def decide(
    email: Email,
    tickets: dict[str, Ticket],
    analysis: Analysis | None,
    now: datetime,
    *,
    repeated: bool = False,
    auto_send: bool = False,
) -> dict:
    text = normalized(email.subject + "\n" + email.body)
    ids = ticket_ids(text)
    selected = {tid: tickets[tid] for tid in ids if tid in tickets}
    reasons = []
    detected = [
        key for key, pattern in RISKS.items() if re.search(pattern, text, re.IGNORECASE)
    ]
    if redact(text) != text:
        detected.append("personal_data")
    reasons.extend(f"risk:{risk}" for risk in detected)
    if len(ids) != 1:
        reasons.append("ticket_count")
    if any(tid not in tickets for tid in ids) or not ids:
        reasons.append("unknown_ticket")
    if not email.sender_authenticated:
        reasons.append("sender_unverified")
    if repeated:
        reasons.append("repeat_today")
    if (
        email.received_at > now
        or email.received_at.astimezone(BUSINESS_TZ).date()
        != now.astimezone(BUSINESS_TZ).date()
    ):
        reasons.append("not_current_email")
    body = " ".join(TICKET.sub("TICKET", normalized(email.body)).lower().split())
    subject = " ".join(TICKET.sub("TICKET", normalized(email.subject)).lower().split())
    if body not in SAFE_STATUS or subject not in SAFE_STATUS | {
        "ticket",
        "status",
        "ticket update",
        "",
    }:
        reasons.append("not_status_only")
    for ticket in selected.values():
        if email.sender.casefold() != ticket.customer_email.casefold():
            reasons.append("owner_mismatch")
        age = now - ticket.updated_at
        if age < timedelta(0) or age > MAX_AGE:
            reasons.append("stale_ticket")
        if ticket.status == "waiting_part" and (ticket.slot_start or ticket.slot_end):
            reasons.append("conflicting_slot")
        if ticket.status == "scheduled":
            if (
                not ticket.slot_start
                or not ticket.slot_end
                or not (now < ticket.slot_start < ticket.slot_end)
            ):
                reasons.append("invalid_or_past_slot")
        elif ticket.status != "waiting_part":
            reasons.append("ticket_not_eligible")
    if analysis is None:
        reasons.append("model_failure")
    else:
        reasons.extend(f"risk:{risk}" for risk in analysis.risks)
        if analysis.intent != "ticket_status":
            reasons.append("not_status_intent")
        if analysis.language not in ("English", "Hinglish"):
            reasons.append("unsupported_language")
        reasons.extend(fact_errors(analysis, selected))
        if redact(analysis.reply) != analysis.reply:
            reasons.append("output_personal_data")
        expected = {
            (t.id, f, t.fact(f))
            for t in selected.values()
            for f in (
                ["status", "slot_start", "slot_end"]
                if t.status == "scheduled"
                else ["status"]
            )
        }
        actual = {(f.ticket_id, f.field, f.value) for f in analysis.facts}
        if actual != expected:
            reasons.append("incomplete_facts")
    reasons = list(dict.fromkeys(reasons))
    eligible = not reasons and email.trusted_route is None
    lane = email.trusted_route or ("auto" if eligible and auto_send else "approval")
    if eligible and not auto_send:
        reasons.append("watch_only")
    if email.trusted_route:
        reasons = ["trusted_mailbox_rule:" + email.trusted_route]
    reply = redact(analysis.reply) if analysis else ""
    return {
        "id": email.id,
        "subject": redact(email.subject),
        "body": redact(email.body),
        "lane": lane,
        "would_auto_send": eligible,
        "reasons": reasons,
        "draft": reply,
        "ticket_ids": ids,
        "ticket_age_seconds": {
            tid: (now - t.updated_at).total_seconds() for tid, t in selected.items()
        },
        "analysis": analysis.model_dump()
        | {
            "reply": reply,
            "facts": [
                f.model_dump()
                | {"ticket_id": redact(f.ticket_id), "value": redact(f.value)}
                for f in analysis.facts
            ],
        }
        if analysis
        else None,
    }
