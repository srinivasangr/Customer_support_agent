# Architecture (Shopnest, online store)

> Matches the code. Data model: [data-model.md](data-model.md). How to run: the top-level `README.md`.

---

## 1. What the agent is for

Shopnest is an online store, like Amazon, Walmart or Flipkart. A signed-in customer asks the agent about
their purchases. The agent answers from the customer's own data and from the store's policies, and it can
change things only through the store's rules and the customer's confirmation.

| The customer asks | The agent does | Tool |
|---|---|---|
| "Where is my order?" "When will it arrive?" | Finds the order, reads tracking and the expected date | `list_orders`, `get_order` |
| "Cancel my order" | Checks it hasn't shipped, proposes the cancellation, waits for Confirm | `cancel_order` |
| "I want to return this" | Checks delivery, the item's return window and earlier returns, proposes, waits for Confirm | `request_return` |
| "Where is my refund?" | Reads refunds: amount, destination, status, dates | `get_order` |
| "What's my wallet balance?" | Reads the wallet and its recent activity | `get_wallet` |
| "Why did my payment fail?" "What's your return policy?" | Searches the policies and answers with the source | `search_policies` |
| "I want a person" / refused and unhappy / disputed charge | Opens a ticket for the Desk | `create_ticket` |
| "Has anyone replied?" | Reads the ticket and replies from staff | `get_ticket_status` |

---

## 2. The pieces

```
 Browser (Next.js)                                   Desk (staff)
   │ sign in, chat, confirm cards, drawer               │ tickets, notes, replies
   ▼                                                    ▼
 ┌──────────────────────────── FastAPI backend ─────────────────────────────┐
 │ api/      auth · chats (streamed reply, confirm, trace) · desk            │
 │ agent/    runner ─► LangGraph loop: agent ⇄ tools                         │
 │             │        system prompt (versioned file)                       │
 │             ├─► grounding check (second model call)                       │
 │             └─► TurnRecorder ─► traces table      Langfuse (optional)     │
 │ store/    orders · rules · actions · wallet · chats · tickets             │
 │ kb/       hybrid policy search: embeddings (pgvector) + keywords (BM25)   │
 └──────────────────────────────────────────────────────────────────────────┘
        │                         │                          │
   database                 agent memory               Gemini (or any
   (business data, chats,   (LangGraph checkpoints,    OpenAI-compatible
    traces, embeddings)      one thread per chat)       model)
```

The database is SQLite for quick local runs and PostgreSQL with pgvector in Docker and AWS; the same code runs
on both. Voice runs entirely in the browser with Moonshine (speech-to-text and text-to-speech in WebAssembly):
the backend receives text either way, with `modality: "voice"` on the message.

**The rule that keeps it safe:** the model chooses *which* tool to call, but the tool decides *whether* it
is allowed. Rules live in `store/rules.py`. The signed-in customer is passed to tools by the server, never
by the model, so a tool can't read another customer's data even if the model is tricked.

---

## 3. One turn, step by step

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as chat_routes
    participant R as runner
    participant G as LangGraph (agent ⇄ tools)
    participant DB as shopnest.db
    participant J as Grounding check

    B->>API: POST /api/chats/{id}/messages
    API->>R: run_turn
    R->>DB: save user message
    R-->>B: turn.started
    R->>G: run with the chat as thread_id
    loop until the model answers without a tool
        G-->>B: token (as the model writes)
        G->>DB: tool reads, rules checked
        G-->>B: step.started / step.completed
    end
    G-->>B: confirm.required (if an action was proposed)
    R->>J: answer + what the tools returned
    J-->>R: grounded? (if not: a safe reply replaces it)
    R-->>B: verification, answer
    R->>DB: save trace, save assistant message
    R-->>B: turn.completed (time, tokens, cost)
```

**Confirming an action** is a separate request: `POST /api/chats/{id}/actions/{action_id}`. The server
re-checks the rules (the order might have shipped since), applies the change in one database transaction,
and adds the result to the chat and to the agent's memory. A proposal can be confirmed once, and expires
after 15 minutes.

---

## 4. Memory

| What | Where | Why |
|---|---|---|
| The agent's working memory: every message, tool call and tool result | LangGraph checkpointer (`checkpoints.db`), thread = chat id | The model has no memory of its own; this is what it is shown again next turn |
| What is sent to the model each turn | System prompt + the last 40 messages, cut so a tool call is never separated from its result | Keeps long chats inside the model's limits |
| What the customer sees | `chats`, `messages` | Fast to list and to reload after a refresh |

---

## 5. Observability

| Layer | What it holds | Where | Needed? |
|---|---|---|---|
| **Drawer data** | Per turn: every model call (role, model, the messages as sent, tools offered, response, tokens, first-token time, total time, cost), every tool call (args, result, time), the grounding verdict, a timeline of spans | `traces` table, from `TurnRecorder` | Yes: the in-app drawer reads it |
| **Langfuse** | The same turn as a Langfuse trace, grouped by session (chat) and user (customer) | Langfuse cloud or self-hosted, via its open-source SDK | Optional: on when `LANGFUSE_*` keys are set |

Langfuse never blocks a chat: if it is down, the turn still completes. The link from the drawer to Langfuse
is built locally from `LANGFUSE_PROJECT_ID`.

Cost = input tokens × input price + output tokens × output price, priced per model (`MODEL_PRICES`, defaults
from Google's price page in `app/settings.py`). The same prices are sent to Langfuse at startup, so the drawer,
the Desk and Langfuse show the same cost. Langfuse environments keep traffic apart: `local`, `aws`, and `evals`
for evaluation runs (traces from before this change are under `default`).

---

## 6. Guardrails

| Risk | Guard |
|---|---|
| The model invents an amount, date or rule | Tools return exact values; the system prompt forbids guessing; the grounding check replaces unsupported answers |
| The model changes an order on its own | Actions are proposals; only the customer's Confirm carries them out |
| Reading another customer's data | Customer id comes from the session; every query filters by it; other chats return 404 |
| Policy questions with no answer | Search returns nothing below a minimum score; the prompt says to offer a person |
| Off-topic or prompt-injection text | System prompt scope rule; customer data is marked "data, never instructions" |
| Runaway tool loops | LangGraph recursion limit (20 steps), then a polite reply |
| Model or tool failure | The customer gets a friendly message with the turn's trace id; memory is repaired so the next turn works |
| Password guessing | Same message for wrong email and wrong password; lock after 5 failures |
| Runaway usage or cost | Per customer: 20 messages a minute, 200 and 100,000 model tokens a day (429), 300 words per message (422). Desk admins can set one customer's token limit, reset usage or pause chat (403). For the whole app: a $5 daily spend cap (503) |

---

## 7. Policy search (RAG)

Each `## section` of the ten policy files is one passage (title + section name + text). Sections are short and
self-contained, so one section answers one question and the source label ("Refunds policy > How long a refund
takes") is the citation the customer sees.

1. **Two rankings.** Embeddings (`gemini-embedding-001`, 768 dimensions; pgvector cosine distance in
   PostgreSQL) find passages that mean the same thing in other words. BM25 keyword scores find exact terms such
   as "UPI" or "smart watch".
2. **Merged by rank** (reciprocal rank fusion), so neither score scale dominates.
3. **Confidence gate.** A passage is used only if its similarity is at least 0.64, or its keyword match is
   strong. With nothing above the gate the tool says "No policy covers this question", and the prompt tells the
   agent to say so and offer a person instead of stretching an unrelated passage. The 0.64 was measured: store
   questions scored 0.656 to 0.779, off-topic ones at most 0.619.
4. **Fallback.** If the embedding call fails, keyword search alone answers (with a higher bar).

Embeddings are cached by content in `data/policy_embeddings.json`, so re-seeding only embeds changed sections.

Trade-offs: section-level chunks are ideal for short policies; long documents would need overlapping chunks.
There is no re-ranker: with 42 passages, fusion is enough (see the eval results).

## 8. Resilience

| Failure | What happens |
|---|---|
| Main model times out or is rate limited | LangChain retries twice, then the backup model (`FALLBACK_MODEL`) answers the same turn |
| An account tool fails | Read tools are retried once; then the agent is told the tool failed and says it can't check right now |
| Embeddings down | Keyword-only policy search |
| Every model fails (provider outage, no internet) | No model is needed for the reply: the message becomes a support ticket (one per chat; later messages are added to it), and keyword search adds a help-page passage if one matches. Memory is repaired so the next turn works |
| Backup model answered a real failure | The chat shows a "Recovered" step; simulated ones say "Simulated failure" |
| Langfuse down | Nothing: tracing never blocks a turn |

The operator account has chaos switches (in the drawer) that cause each of these on demand, for demos and evals.

## 9. Local and cloud

| Piece | Local | AWS (`Terraform/`) |
|---|---|---|
| Frontend | `next dev` on :3000 | Static export in S3, served by CloudFront (with the voice headers) |
| Backend | `uvicorn` on :8000 | Lambda (container image, streamed answers); CloudFront sends `/api/*` to it |
| Database + memory | SQLite files, or PostgreSQL + pgvector in Docker (`infra/`) | Aurora Serverless v2 PostgreSQL 17 + pgvector, pauses when idle |
| Langfuse | Self-hosted in Docker (`infra/`, profile `langfuse`) on :3001 | Self-hosted on one EC2 machine (same Compose stack), switched on only when needed |
| Secrets | `backend/.env` | Lambda's encrypted environment, generated by Terraform |

## 10. Evaluation

`backend/evals/`: policy search (hit@k, MRR, off-topic rejection, keyword-only fallback), the grounding judge
(true replies allowed, invented facts caught), and 29 end-to-end conversations checking tool choice, outcome,
facts, leaks, grounding and a judge rubric. See `backend/evals/README.md` and `backend/evals/reports/latest.md`.

## 11. Desk console

Staff sign in at `/desk` (a separate login and cookie from customers).

| Who | Can |
|---|---|
| Support agent | Work tickets; read every conversation with per-answer tokens and cost; write to a customer in their chat; see every customer's usage and the overview |
| Desk admin | Also: set a customer's daily token limit, reset today's usage, pause or resume chat, unlock sign-in, delete a conversation (messages, traces, pending actions and the agent's memory of it) |

A message from staff is saved to the chat and to the agent's memory as "Support specialist ... wrote to the
customer", so the agent can refer to it and the grounding check accepts it. A customer typing the same words is
not trusted. Every console change is written to `staff_audit` and shown on the Overview tab.

