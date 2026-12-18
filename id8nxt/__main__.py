import json
import os
import smtplib
import ssl
import sys
from datetime import UTC, datetime
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .engine import decide
from .evaluate import NOW, cases, message, saved, tickets_from
from .llm import generate
from .models import Email
from .store import Store


def smtp(to, text):
    mail = EmailMessage()
    mail["From"] = os.environ["SMTP_FROM"]
    mail["To"] = to
    mail["Subject"] = "Service request update"
    mail.set_content(text)
    with smtplib.SMTP_SSL(
        os.environ["SMTP_HOST"], 465, context=ssl.create_default_context(), timeout=30
    ) as server:
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        server.send_message(mail)


def deliver(store, mid, tickets, now, send):
    email, a, repeated = store.load_delivery(mid)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = store.get(mid)
        if row["lane"] == "auto" and row["review_status"] == "pending":
            check = decide(
                email, tickets, a, now, repeated=repeated, auto_send=store.auto_send
            )
            if check["lane"] != "auto":
                db.execute(
                    "UPDATE messages SET result=?,version=version+1 WHERE id=?",
                    (json.dumps(check | {"metrics": row["metrics"]}), mid),
                )
                return
        elif (
            row["review_status"] != "approved"
            or row["lane"] != "approval"
            or row.get("suggested_route")
        ):
            return
        db.execute(
            "UPDATE messages SET state='sending',version=version+1 WHERE id=?", (mid,)
        )
    try:
        send(email.sender, row["draft"])
    except Exception:
        with store.connect() as db:
            db.execute(
                "UPDATE messages SET state='delivery_unknown' WHERE id=?", (mid,)
            )
        raise
    with store.connect() as db:
        db.execute("UPDATE messages SET state='sent' WHERE id=?", (mid,))


def serve(store, out):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, body, kind="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body.encode())

        def do_GET(self):
            if self.headers.get("Host") != "127.0.0.1:8765":
                return self.send_error(403)
            if self.path == "/":
                return self.reply((out / "review.html").read_text(), "text/html")
            if self.path == "/queue":
                return self.reply(
                    json.dumps({"rows": store.rows(), "auto": store.auto_send})
                )
            self.send_error(404)

        def do_POST(self):
            if (
                self.path != "/review"
                or self.headers.get("Origin") != "http://127.0.0.1:8765"
                or self.headers.get("Host") != "127.0.0.1:8765"
            ):
                return self.send_error(403)
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 50000:
                    raise ValueError("Invalid request length")
                data = json.loads(self.rfile.read(size))
                store.review(data["id"], data["action"], data["draft"], data["version"])
                store.export(out)
                self.reply("{}")
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                self.reply(json.dumps(str(exc)), status=400)

    print("http://127.0.0.1:8765", flush=True)
    HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()


def main():
    os.umask(0o077)
    cmd = sys.argv[1]
    live = os.getenv("LIVE") == "1"
    out = Path("private/out" if live else "out")
    store = Store(out / "queue.sqlite")
    if cmd == "review":
        return serve(store, out)
    if cmd in ("on", "off") and live:
        store.set_mode(cmd == "on")
        return
    if cmd == "run":
        if live:
            if not os.getenv("OPENAI_API_KEY"):
                raise SystemExit("Set OPENAI_API_KEY for live drafting")
            tickets = tickets_from("private/tickets.json")
            emails = [
                Email.model_validate_json(line)
                for line in Path("private/emails.jsonl").read_text().splitlines()
            ]
            for e in sorted(emails, key=lambda e: e.received_at):
                store.process(e, tickets, datetime.now(UTC), generate)
        else:
            answers = saved()
            tickets = tickets_from("eval/tickets.json")
            for case in cases()[:24]:
                e = message(case)
                store.process(
                    e,
                    tickets,
                    NOW,
                    lambda _, mid=e.id: (answers[mid], {"source": "synthetic"}),
                )
        (out / "review.html").write_text(Path("id8nxt/review.html").read_text())
    elif cmd == "dispatch" and live:
        if not all(
            os.getenv("SMTP_" + key) for key in ("HOST", "FROM", "USER", "PASSWORD")
        ):
            raise SystemExit("Configure SMTP first")
        for row in store.rows():
            try:
                deliver(
                    store,
                    row["id"],
                    tickets_from("private/tickets.json"),
                    datetime.now(UTC),
                    smtp,
                )
            finally:
                store.export(out)
    else:
        raise SystemExit(
            "Use run or review. Live mode also supports on, off and dispatch."
        )
    store.export(out)
    print(out / "queue.json", len(store.rows()), "messages")


if __name__ == "__main__":
    main()
