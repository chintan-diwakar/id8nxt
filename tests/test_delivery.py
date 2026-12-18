import pytest
from conftest import NOW
from test_pipeline import answer

from id8nxt.__main__ import deliver
from id8nxt.store import Store


@pytest.mark.parametrize("mode", ["on", "off", "changed", "failed"])
def test_delivery_rechecks_and_never_retries(tmp_path, email, ticket, mode):
    store = Store(tmp_path / "db")
    store.set_mode(True)
    tickets = {ticket.id: ticket}
    store.process(email, tickets, NOW, lambda _: (answer(ticket), {}))
    calls = []

    def send(to, text):
        calls.append(to)
        if mode == "failed":
            raise TimeoutError

    if mode == "off":
        store.set_mode(False)
    if mode == "changed":
        tickets.clear()
    for _ in range(2):
        try:
            deliver(store, email.id, tickets, NOW, send)
        except TimeoutError:
            assert mode == "failed"
    assert len(calls) == int(mode in ("on", "failed"))
    assert store.get(email.id)["review_status"] == {
        "on": "sent",
        "failed": "delivery_unknown",
    }.get(mode, "pending")
