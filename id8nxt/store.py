import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .engine import BUSINESS_TZ, decide, prepare, redact, ticket_ids
from .models import Analysis, Email, Ticket


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL, result TEXT NOT NULL,
                    analysis TEXT, repeated INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                    version INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS first_email (
                    ticket TEXT, day TEXT, message TEXT, PRIMARY KEY(ticket, day)
                );
                CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), auto_send INTEGER);
                INSERT OR IGNORE INTO settings VALUES (1, 0);
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, message TEXT, action TEXT, at TEXT, edited INTEGER
                );
            """)
        os.chmod(self.path, 0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=60)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @property
    def auto_send(self) -> bool:
        with self.connect() as db:
            return bool(
                db.execute("SELECT auto_send FROM settings WHERE id=1").fetchone()[0]
            )

    def set_mode(self, auto_send: bool):
        with self.connect() as db:
            db.execute("UPDATE settings SET auto_send=? WHERE id=1", (int(auto_send),))

    def get(self, message_id: str) -> dict:
        with self.connect() as db:
            row = db.execute(
                "SELECT result, state, version FROM messages WHERE id=?", (message_id,)
            ).fetchone()
        if row is None:
            raise KeyError(message_id)
        return json.loads(row["result"]) | {
            "review_status": row["state"],
            "version": row["version"],
        }

    def rows(self) -> list[dict]:
        with self.connect() as db:
            ids = [
                row[0] for row in db.execute("SELECT id FROM messages ORDER BY rowid")
            ]
        return [self.get(mid) for mid in ids]

    def process(
        self, email: Email, tickets: dict[str, Ticket], now: datetime, model
    ) -> dict:
        safe_email = email.model_copy(
            update={"body": redact(email.body), "subject": redact(email.subject)}
        )
        day = email.received_at.astimezone(BUSINESS_TZ).date().isoformat()
        initial = decide(email, tickets, None, now)
        initial["metrics"] = {}
        initial["reasons"] = ["processing_or_interrupted:manual_review_required"]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM messages WHERE id=?", (email.id,)).fetchone():
                return self.get(email.id)
            repeated = False
            for tid in ticket_ids(email.subject + "\n" + email.body):
                db.execute(
                    "INSERT OR IGNORE INTO first_email VALUES (?, ?, ?)",
                    (tid, day, email.id),
                )
                first = db.execute(
                    "SELECT message FROM first_email WHERE ticket=? AND day=?",
                    (tid, day),
                ).fetchone()[0]
                repeated |= first != email.id
            db.execute(
                "INSERT INTO messages(id,email,result,repeated) VALUES (?, ?, ?, ?)",
                (
                    email.id,
                    safe_email.model_dump_json(),
                    json.dumps(initial),
                    int(repeated),
                ),
            )
        analysis = None
        try:
            analysis, metrics = model(prepare(email, tickets, now))
        except Exception as exc:  # noqa: BLE001
            # Exception messages can contain the request body or personal data.
            metrics = {"error": type(exc).__name__}
        result = decide(
            email, tickets, analysis, now, repeated=repeated, auto_send=self.auto_send
        )
        if email.trusted_route and not self.auto_send:
            result.update(lane="approval", suggested_route=email.trusted_route)
        result["metrics"] = metrics
        with self.connect() as db:
            db.execute(
                "UPDATE messages SET result=?, analysis=? WHERE id=? AND version=0 AND state='pending'",
                (
                    json.dumps(result),
                    json.dumps(result["analysis"]) if analysis else None,
                    email.id,
                ),
            )
        return self.get(email.id)

    def review(self, message_id: str, action: str, draft: str, version: int):
        if action not in ("approve", "reject", "edit"):
            raise ValueError("Unknown review action")
        if action != "reject" and (
            not draft.strip() or len(draft) > 6000 or redact(draft) != draft
        ):
            raise ValueError(
                "Draft is empty, too long, or contains personal identifiers"
            )
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM messages WHERE id=?", (message_id,)
            ).fetchone()
            if (
                row is None
                or row["version"] != version
                or row["state"] not in ("pending", "edited")
            ):
                raise ValueError(
                    "Message changed or was already reviewed. Reload the queue."
                )
            result = json.loads(row["result"])
            if result["lane"] != "approval" or result.get("suggested_route"):
                raise ValueError("Only approval queue messages can be reviewed")
            edited = draft != result["draft"]
            result["review_edited"] = result.get("review_edited", False) or edited
            if action != "reject":
                result["draft"] = draft
            state = {"approve": "approved", "reject": "rejected", "edit": "edited"}[
                action
            ]
            db.execute(
                "UPDATE messages SET result=?, state=?, version=version+1 WHERE id=?",
                (json.dumps(result), state, message_id),
            )
            db.execute(
                "INSERT INTO audit(message,action,at,edited) VALUES (?, ?, ?, ?)",
                (message_id, action, datetime.now(UTC).isoformat(), int(edited)),
            )

    def export(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = directory / "queue.json"
        temporary = directory / "queue.json.tmp"
        temporary.write_text(
            json.dumps(self.rows(), ensure_ascii=False, indent=2) + "\n"
        )
        os.chmod(temporary, 0o600)
        temporary.replace(target)

    def load_delivery(self, message_id: str) -> tuple[Email, Analysis | None, bool]:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM messages WHERE id=?", (message_id,)
            ).fetchone()
        if row is None:
            raise KeyError(message_id)
        return (
            Email.model_validate_json(row["email"]),
            Analysis.model_validate_json(row["analysis"]) if row["analysis"] else None,
            bool(row["repeated"]),
        )
