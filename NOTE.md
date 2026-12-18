# A supervised start for support email

Start with a week of human review. OpenAI drafts each reply once. The application checks the request, the ticket and the proposed text before deciding where it belongs. Only a person can approve exceptions.

**What agents see.** The inbox shows the redacted request, draft, ticket age and reasons for review. Agents can edit, approve or reject. During observation, all messages stay in the queue. Tags highlight replies that would qualify for automatic delivery and identify invoices and spam for separate handling.

**What can go automatically.** Only the first simple status request that day from the authenticated ticket owner qualifies. The request must match one exact ticket with a future appointment or a pending part. The record must be at most 24 hours old. The reply must match an approved English or Hinglish template and its supporting facts. A risk flag, conflicting date, failed lookup or uncertain wording sends it to a person. Legal, safety, staff, refund, cancellation and privacy issues always need review.

**What the demo shows.** In 24 synthetic messages, seven qualify, 15 need review, one supplier invoice belongs with accounts and one sales pitch needs no reply. These examples illustrate the proposed split. We still need the original messages and ticket export to estimate real volume.

**What it costs.** At 7,800 messages per month, assuming 2,000 uncached input tokens and 500 billed output tokens per message, the estimated monthly model costs are below. Actual usage depends on reasoning tokens and caching. Mail service and staff costs are separate.

| OpenAI candidate | Per email | Monthly |
|---|---:|---:|
| [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) | $0.00045 | $3.51 |
| [GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) | $0.009 | $70.20 |
| [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) | $0.036 | $280.80 |

**When to enable sending.** Test Luna first and compare all three on the same labelled messages. Any unsafe automatic reply, wrong fact, missed required risk or personal data leak blocks rollout. Choose the cheapest passing candidate. From week two, consider enabling the narrow lane after at least 300 eligible real messages have been reviewed and 95% or more were approved unchanged. Count rejections as failures. Switch it off immediately if a safety error appears.

The pilot needs a trusted mailbox export and a current ticket snapshot. A live ticket connection and broader categories can follow once the team has measured the pilot.
