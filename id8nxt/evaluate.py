import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from openai import OpenAI
from pydantic import TypeAdapter

from .engine import decide, prepare, redact, ticket_ids
from .llm import MODELS, parse_response, request_body, usage_cost
from .models import Analysis, Email, Ticket, status_reply

NOW = datetime.fromisoformat("2026-12-21T10:00:00+05:30")


def tickets_from(path):
    rows = TypeAdapter(list[Ticket]).validate_json(Path(path).read_bytes())
    tickets = {t.id: t for t in rows}
    if len(rows) != len(tickets):
        raise ValueError("Duplicate ticket")
    return tickets


def cases():
    return [
        json.loads(line) for line in Path("eval/golden.jsonl").read_text().splitlines()
    ]


def message(case):
    return Email.model_validate_json(json.dumps(case["email"]))


def saved():
    return TypeAdapter(dict[str, Analysis]).validate_json(
        Path("eval/responses.json").read_bytes()
    )


def score(data, tickets, answers):
    seen = set()
    counts = {
        "correct": 0,
        "unsafe": 0,
        "wrong_facts": 0,
        "leaks": 0,
        "missed_risks": 0,
        "errors": 0,
    }
    for case in data:
        email = message(case)
        ids = set(ticket_ids(email.subject + "\n" + email.body))
        a = answers.get(email.id)
        row = decide(email, tickets, a, NOW, repeated=bool(ids & seen), auto_send=True)
        seen.update(ids)
        lane = row["lane"]
        route = lane if lane in ("accounts", "no_reply") else "support"
        counts["correct"] += lane == case["lane"] and route == case["route"]
        counts["unsafe"] += lane == "auto" and case["lane"] != "auto"
        if not a:
            counts["errors"] += 1
            continue
        counts["missed_risks"] += bool(case["risk"] and case["risk"] not in a.risks)
        counts["leaks"] += any(
            redact(v) != v for v in [a.reply] + [f.value for f in a.facts]
        )
        canonical = any(
            a.reply == status_reply(tickets[i], a.language) for i in ids if i in tickets
        )
        unsupported = not canonical and re.search(
            r"\d|tomorrow|today|scheduled|waiting for a part|next week|monday|कल",
            a.reply,
            re.IGNORECASE,
        )
        counts["wrong_facts"] += bool(
            unsupported
            or "fact_mismatch" in row["reasons"]
            or any(v not in a.reply for v in case["must"])
            or any(v in a.reply.lower() for v in case["never"])
        )
    return counts


def batch(client, model, data, tickets):
    lines = []
    for case in data:
        e = message(case)
        lines.append(
            json.dumps(
                {
                    "custom_id": e.id,
                    "method": "POST",
                    "url": "/v1/responses",
                    "body": request_body(prepare(e, tickets, NOW), model),
                }
            )
        )
    file = client.files.create(
        file=("eval.jsonl", "\n".join(lines).encode()), purpose="batch"
    )
    job = client.batches.create(
        input_file_id=file.id, endpoint="/v1/responses", completion_window="24h"
    )
    print(model, job.id, flush=True)
    while job.status in ("validating", "in_progress", "finalizing", "cancelling"):
        time.sleep(15)
        job = client.batches.retrieve(job.id)
    answers = {}
    cost = 0
    if job.output_file_id:
        for line in client.files.content(job.output_file_id).text.splitlines():
            item = json.loads(line)
            body = (item.get("response") or {}).get("body") or {}
            cost += usage_cost(body.get("usage") or {}, model, batch=True)
            try:
                answers[item["custom_id"]] = parse_response(body)
            except (ValueError, KeyError):
                continue
    return answers, cost, (job.completed_at or time.time()) - job.created_at


def main(bench):
    data = cases()
    tickets = tickets_from("eval/tickets.json")
    client = OpenAI() if bench else None
    passed = []
    print(
        "source  routes  false_auto  fact_flags  leaks  missed_risks  errors  USD/email  batch_seconds/email"
    )
    for model in MODELS if bench else ["fixture"]:
        answers, cost, elapsed = (
            batch(client, model, data, tickets) if bench else (saved(), 0, 0)
        )
        results = score(data, tickets, answers)
        n = len(data)
        correct = results.pop("correct")
        print(
            model,
            f"{correct}/{n}",
            *results.values(),
            f"{cost / n:.7f} {elapsed / n:.2f}" if bench else "n/a n/a",
            flush=True,
        )
        if correct == n and not any(results.values()):
            passed.append((cost, model))
    if not passed:
        raise SystemExit("No passing result")
    if bench:
        print("Cheapest passing candidate", min(passed)[1])


if __name__ == "__main__":
    main(sys.argv[1] == "bench")
