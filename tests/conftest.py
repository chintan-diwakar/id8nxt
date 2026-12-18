from datetime import UTC, datetime, timedelta

import pytest

from id8nxt.models import Email, Ticket

NOW = datetime(2026, 12, 21, 9, tzinfo=UTC)


@pytest.fixture
def ticket():
    return Ticket(
        id="SR-40133",
        status="scheduled",
        customer_email="owner@example.test",
        updated_at=NOW,
        slot_start=NOW + timedelta(hours=2),
        slot_end=NOW + timedelta(hours=4),
    )


@pytest.fixture
def email():
    return Email(
        id="mail-1",
        sender="owner@example.test",
        sender_authenticated=True,
        subject="SR-40133",
        body="What is the status of SR-40133?",
        received_at=NOW,
    )
