# Shopnest support backend

A customer support agent for an online store. Customers sign in and ask about orders, delivery,
cancellations, returns, refunds, payments and the wallet. The agent looks things up, applies the store's
rules, asks the customer to confirm any change, and hands cases to a person when it should.

## Run it locally

```bash
cd backend
uv sync                                  # install
cp .env.example .env                     # then set LLM_API_KEY
uv run python -m scripts.seed            # create shopnest.db with the demo data
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs
uv run pytest                            # tests (no API key needed)
uv run python -m evals.run all           # evaluations with the real model (see evals/README.md)
```

Without Docker this uses SQLite and in-Python vector search. With `..\setup.ps1` it uses PostgreSQL + pgvector.

Demo logins are in `data/seed/demo_accounts.md`.

## Folders

| Folder | What it holds |
|---|---|
| `app/api` | HTTP routes: sign-in, chats (with a streamed reply), confirmations, the Desk |
| `app/agent` | The agent: LangGraph loop, tools, system prompt, grounding check, tracing |
| `app/store` | Database reads and writes, and the store's rules (`rules.py`) |
| `app/kb` | Hybrid policy search (embeddings + keywords) over `data/policies` |
| `evals` | Evaluation cases, runner and reports |
| `data` | `schema.sql`, the demo dataset, and the policy documents |
| `scripts/seed.py` | Resets the database to the demo data |

## How a turn works

1. `POST /api/chats/{id}/messages` with `{"text": "..."}` opens a stream (Server-Sent Events).
2. The LangGraph loop calls the model. The model picks tools; the tools read the database and apply the rules.
   The signed-in customer comes from the session, so a tool can never read someone else's data.
3. Cancelling or returning never happens directly. The tool proposes it, the browser shows a card, and
   `POST /api/chats/{id}/actions/{action_id}` with `{"decision": "confirm"}` carries it out.
4. A second model call checks the answer against what the tools returned. If it isn't supported, the
   customer gets a safe reply instead.
5. The messages and a trace of the turn are saved.

Events in the stream, in order: `turn.started`, then any of `token`, `step.started`, `step.completed`,
`confirm.required`, `ticket.created`, `verification`, then `answer` (the final text), and `turn.completed`.
If something fails: `error`.

## Memory and observability

- **Conversation memory**: LangGraph's checkpointer, in `checkpoints.db`, one thread per chat.
- **What the customer sees**: the `chats` and `messages` tables.
- **The drawer**: the `traces` table, one row per turn: every model call with the prompt as sent, the tools
  offered, the response, tokens, time and cost, plus every tool call and the grounding verdict.
  `GET /api/chats/{id}/turns/{n}/trace` returns it.
- **Langfuse** (optional): set the `LANGFUSE_*` keys and every turn is also sent to Langfuse, grouped by
  chat (session) and customer (user). If Langfuse is down, chats keep working.

## The Desk

Staff sign in at `POST /api/desk/login` and work tickets: assign, add a private note, reply, change status.
A reply appears in the customer's chat, and the agent can report it with `get_ticket_status`.
