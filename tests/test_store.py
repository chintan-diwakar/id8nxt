from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import NOW
from test_pipeline import answer

from id8nxt.store import Store


def test_replay_and_restart_do_not_call_model_twice(tmp_path, email, ticket):
    calls = []

    def model(payload):
        calls.append(payload)
        return answer(ticket), {"source": "test"}

    path = tmp_path / "queue.sqlite"
    first = Store(path).process(email, {ticket.id: ticket}, NOW, model)
    again = Store(path).process(email, {ticket.id: ticket}, NOW, model)
    assert first == again
    assert len(calls) == 1
    second = Store(path).process(
        email.model_copy(update={"id": "second"}), {ticket.id: ticket}, NOW, model
    )
    assert "repeat_today" in second["reasons"]


def test_concurrent_claim_has_one_first_email(tmp_path, email, ticket):
    path = tmp_path / "queue.sqlite"
    Store(path)

    def process(index):
        return Store(path).process(
            email.model_copy(update={"id": str(index)}),
            {ticket.id: ticket},
            NOW,
            lambda _: (answer(ticket), {}),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(process, range(2)))
    assert sum(r["would_auto_send"] for r in results) == 1


def test_review_is_durable_and_optimistic(tmp_path, email, ticket):
    store = Store(tmp_path / "queue.sqlite")
    store.process(email, {ticket.id: ticket}, NOW, lambda _: (answer(ticket), {}))
    store.review(email.id, "approve", "Reviewed reply", 0)
    result = Store(store.path).get(email.id)
    assert result["review_status"] == "approved"
    assert result["draft"] == "Reviewed reply"
    assert result["review_edited"] is True
    with pytest.raises(ValueError, match="changed"):
        store.review(email.id, "reject", "", 0)


def test_failed_model_queues_and_is_not_retried(tmp_path, email, ticket):
    store = Store(tmp_path / "queue.sqlite")

    def broken(_):
        raise TimeoutError("sensitive text 9876543210")

    row = store.process(email, {ticket.id: ticket}, NOW, broken)
    assert row["lane"] == "approval"
    assert row["metrics"]["error"] == "TimeoutError"
    assert "9876543210" not in str(row)


def test_review_cannot_reactivate_routed_or_sent_mail(tmp_path, email, ticket):
    store = Store(tmp_path / "queue.sqlite")
    routed = email.model_copy(update={"trusted_route": "no_reply"})
    store.process(routed, {}, NOW, lambda _: (answer(ticket), {}))
    with pytest.raises(ValueError):
        store.review(email.id, "approve", "test", 0)
