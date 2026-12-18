# OpenAI pilot design

[Client proposal, costs and rollout](../NOTE.md) · [Operator guide](../README.md)

1. Import in arrival order. A durable SQLite claim reserves each message ID and the first contact per ticket per Kolkata day. A rerun reuses the decision. Include the full day of messages before enabling automation.
2. Normalize digits and redact common formats of Aadhaar, phone, card and email identifiers. Only exact ticket keys resolve. Record age at lookup. Supply ticket facts only when the authenticated sender matches the owner. Never put the sender field or the raw export in the prompt.
3. Use one [Responses API request with Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) and low reasoning effort. The schema contains no send action. Refusal, incomplete output, invalid JSON or timeout leaves a human task. Storage is disabled for the response. [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data) still apply to logs and batch files.
4. Compare facts with the exact record. Only a complete approved template can pass, so an extra date, time or promise fails even if omitted from the facts list. Human reviewers verify free prose. Pattern matching cannot detect every disguised identifier or false statement.
5. Apply the [rules](../id8nxt/engine.py). Require a positive match for a simple status question in addition to model intent. Use trusted mailbox classifications for accounts and no reply. The accounts lane is a handoff in the export. An accounts worker must consume it. The system never forwards an invoice to an address supplied in an email.
6. At dispatch, recheck automatic candidates against the current export, clock and switch. Claim delivery before SMTP. Investigate uncertain outcomes with the mail provider before any manual retry. The switch cannot recall an in-flight message.

## Evidence required

Run offline replay on each change. The fixture answers are hand-authored. The [Batch API](https://developers.openai.com/api/docs/guides/batch) benchmark submits a separate job per model at half standard rates. Each job may take 24 hours. Compare outputs by message ID. The table shows aggregate job time divided by message count. Live queue metrics show synchronous seconds. Usage estimates include cached reads and output tokens, excluding cache-write premiums and regional charges.

Review every flagged case and sample unflagged drafts. The automated fact score uses labelled requirements, forbidden phrases, declared facts and conservative temporal patterns. A passing score alone cannot establish factual accuracy. Measure unedited approval among completed watch candidates using would_auto_send, review_status and review_edited. The operator makes the rollout decision. The switch does not enforce the sample size.
