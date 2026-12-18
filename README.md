# id8nxt

[Client note](NOTE.md) · [Revised plan](docs/PLAN.md)

## Demo

[Watch the 67-second walkthrough](demo/id8nxt-demo.mp4) · [Download subtitles](demo/id8nxt-demo.srt)

See how the inbox checks a ticket update, flags a refund request and lets an agent edit and approve the reply. The demo uses 24 synthetic emails with sending disabled.

## Run locally

Use Python 3.11+, uv and Make. Run from this directory.

```sh
make run
make review
```

Open [the local inbox](http://127.0.0.1:8765). The synthetic demo writes out/queue.json, out/review.html and a private SQLite database. Use the local server to save reviews. Repeated imports preserve edits. The demo cannot send email.

- `make test` runs lint, pytest and offline replay without credentials.
- `make eval` scores 24 synthetic examples and 20 edge cases from eval/golden.jsonl against saved responses.
- `make bench` uses OPENAI_API_KEY and incurs API charges. It compares three models on the same cases. Only use approved, de-identified evaluation data.

## Live pilot

Keep real data in the ignored private directory. Use a single trusted operator on localhost. The page has no multi-user authentication. Restrict access to the database, which retains sender addresses. Apply your retention policy to local exports and backups.

1. Put one Email object per line in private/emails.jsonl. Use the nested email field from [the fixtures](eval/golden.jsonl) as the shape. Use opaque stable IDs, timezone-aware timestamps and plain text. Only a trusted importer may assert sender_authenticated or trusted_route. Populate the latter from validated supplier or spam rules. A From header alone cannot authenticate the sender.
2. Put a JSON array matching [the ticket export](eval/tickets.json) in private/tickets.json. Use five-digit SR IDs. Set updated_at to the time the facts were verified. Keep absent slots null.
3. Set OPENAI_API_KEY outside the repository. Run `LIVE=1 make run` and `LIVE=1 make review` with the demo server stopped. Inspect private/out/queue.json. The default model is Luna. The watch queue includes two read-only route types under Other routes. Review interrupted imports manually. An edit or rejection takes precedence over a late model response.
4. For actual delivery configure SMTP_HOST, SMTP_FROM, SMTP_USER and SMTP_PASSWORD for authenticated TLS on port 465. Running `LIVE=1 uv run python -m id8nxt dispatch` sends approved replies and eligible automatic replies. Approval authorizes the exact reviewed text. Recheck time-sensitive facts before approving. The command is separate from import. Run it after imports and reviews in the operational workflow.
5. After the [pilot criteria](NOTE.md) are met, use `LIVE=1 uv run python -m id8nxt on` for new messages. Use `LIVE=1 uv run python -m id8nxt off` to stop automatic delivery. Already approved manual replies remain eligible. Check sending and delivery_unknown records against provider logs. Neither retries automatically.
