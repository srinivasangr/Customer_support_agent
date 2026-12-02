# Customer Support Agent (Shopnest)

A support agent for an online store, by chat and by voice. Customers sign in, and the agent looks up their
orders, delivery, refunds and wallet, answers policy questions with cited sources, cancels orders and books
returns after the customer confirms, and hands cases to a human on the support Desk when it should.

| Folder | What it is |
|---|---|
| `frontend/` | Next.js app: sign-in, chat with live steps, voice mode, observability drawer, support Desk |
| `backend/` | FastAPI + LangGraph agent, store data and rules, policy search, tracing, evaluations |
| `infra/` | Docker Compose for local PostgreSQL + pgvector and self-hosted Langfuse |
| `Terraform/` | AWS deployment, serverless: CloudFront + S3, Lambda, Aurora Serverless v2 + pgvector, Langfuse on EC2 on demand |
| `docs/` | [Architecture](docs/architecture.md), [data model](docs/data-model.md) |

Step-by-step setup, secrets, AWS hosting, pause and destroy: **[GUIDE.md](GUIDE.md)**.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node.js 20+, Docker Desktop, and a Gemini API key.

```powershell
.\setup.ps1 -Langfuse          # or ./setup.sh --langfuse  (drop the flag to skip Langfuse)
# add your key: LLM_API_KEY=... in backend\.env
cd backend;  uv run uvicorn app.main:app --reload --loop asyncio:SelectorEventLoop   # API on :8000
cd frontend; npm run dev                              # app on http://localhost:3000
```

The setup script generates local secrets, starts PostgreSQL + pgvector (and Langfuse on
http://localhost:3001), writes `backend/.env`, installs dependencies and seeds the demo data.

On Windows, `--loop asyncio:SelectorEventLoop` is needed with PostgreSQL (its async driver can't use Windows'
default event loop). macOS, Linux and the Docker image don't need it.

No Docker? `backend/README.md` runs the same app on SQLite.

**Demo logins** (all synthetic): `backend/data/seed/demo_accounts.md`. The sign-in pages list them (customers on
the main page, staff on `/desk`); clicking one fills in the form. The backend reads them from the seed file, since
the database only keeps password hashes. Turn the list off with `SHOW_DEMO_ACCOUNTS=false` in `backend/.env`. A few to start with:

| Login | Try |
|---|---|
| liam.carter@example.com / `Demo-1001!` | "I want to return the jacket", "what's my wallet balance?" |
| sofia.martinez@example.com / `Demo-1002!` | "where are my earbuds?" (by voice) |
| lukas.becker@example.com / `Demo-1005!` | "return my smart watch" (window closed, then ask for a person) |
| operator@shopnest.example / `Operator-1000!` | Chaos switches and metrics in the drawer |
| Desk agent: alex.morgan@shopnest.example / `Desk-0001!` | `/desk`: tickets, every conversation, write to a customer |
| Desk admin: jordan.lee@shopnest.example / `Admin-0002!` | `/desk`: also token limits, reset usage, pause chat, unlock sign-in, delete conversations |

## How it works

- **Agent:** a LangGraph loop (model ⇄ 8 tools). The model picks the tool; the tool applies the store's rules and
  only ever sees the signed-in customer. Cancellations and returns become confirmation cards; nothing changes
  until the customer clicks Confirm.
- **Policy search (RAG):** hybrid search, embeddings in pgvector plus BM25 keywords, merged by rank, with a
  similarity gate so unanswerable questions get "not covered, shall I pass this to a person?".
- **Grounding check:** a second model checks every answer against what the tools returned; an unsupported answer
  is withheld.
- **Voice:** Moonshine speech-to-text and text-to-speech run in the browser (WebAssembly). Live transcript,
  waveform, and barge-in: speaking over the agent stops it.
- **Memory:** one LangGraph thread per chat, shared by typed and spoken turns.
- **Observability:** every turn's model calls, prompts, tool calls, timings, tokens and cost in the in-app drawer,
  and in self-hosted Langfuse.
- **Resilience:** backup model, tool retries, keyword-only search fallback, and chaos switches to show each
  failure live. If no model can answer at all (provider outage, no internet), the backend still replies: it hands
  the message to a person as a ticket and adds any help-page passage keyword search finds.
- **Limits:** per customer, 100,000 model tokens and 200 messages a day, 20 a minute, 300 words per message; a
  daily spend cap for the whole app. Customers see their allowance in the sidebar.
- **Desk console** (staff only): tickets, every conversation with its token cost, writing to a customer (the agent
  sees it too), per-customer usage, and an audit log. Admins can change a customer's token limit, reset usage,
  pause chat, unlock sign-in and delete conversations.

Details: [docs/architecture.md](docs/architecture.md).

## Evaluations

```powershell
cd backend; uv run python -m evals.run all
```

Latest run (`backend/evals/reports/latest.md`, PostgreSQL + pgvector, prompt `system_v4`):

| Suite | Result |
|---|---|
| Policy search, hybrid | right section in the top 3 for 88% of questions (first for 63-75% across runs); 100% of off-topic questions rejected |
| Policy search, keyword only (fallback) | top 3: 50% |
| Grounding judge | 12/12: all true replies allowed, all invented facts caught |
| Agent, 29 conversations | 29/29 passed: tool choice, confirm/ticket outcome, no data leaks and grounding all 100%; p50 5.3 s per answer, about $0.12 for the whole run |

Earlier runs found two real problems that are now fixed: the order data didn't state the refund amount of a
return in progress (the agent worked it out, and the grounding check rightly withheld the answer), and the
off-topic rule was too soft (the agent once answered a trivia question).

## Deploy to AWS

See [GUIDE.md](GUIDE.md) section 3 (design and costs in `Terraform/README.md`): `.\Terraform\deploy.ps1`
creates everything (after showing the plan) and uploads both apps. It is serverless, so it costs about $10-12 a
month while idle. `.\Terraform\langfuse.ps1 on` / `off` runs Langfuse only when needed, and
`.\Terraform\destroy.ps1` removes everything.
