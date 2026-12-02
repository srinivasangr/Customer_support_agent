# Customer Support Agent (Shopnest)

A support agent for an online store, by chat and by voice. Customers sign in, and the agent looks up their
orders, delivery, refunds and wallet, answers policy questions with cited sources, cancels orders and books
returns after the customer confirms, and hands cases to a human on the support Desk when it should.

## Live demo

**https://d19dldnf6cq9ee.cloudfront.net** (hosted on AWS, serverless)

- Customers: click a demo account on the sign-in page to fill the form, then **Sign in**.
- Support staff: **https://d19dldnf6cq9ee.cloudfront.net/desk** (accounts listed on that page).
- The first request after a quiet period takes 10-20 seconds (the backend starts and the database wakes up);
  after that, answers take a few seconds.
- All data is synthetic. Voice works in Chrome and Edge (allow the microphone).

| Login | Password | Try |
|---|---|---|
| liam.carter@example.com | `Demo-1001!` | "I want to return the jacket", "what's my wallet balance?" |
| sofia.martinez@example.com | `Demo-1002!` | "Where are my earbuds?" (by voice) |
| lukas.becker@example.com | `Demo-1005!` | "Return my smart watch" (window closed), then ask for a person |
| operator@shopnest.example | `Operator-1000!` | Chaos switches and metrics in the Observability drawer |
| alex.morgan@shopnest.example (Desk) | `Desk-0001!` | Tickets, every conversation, write to a customer |
| jordan.lee@shopnest.example (Desk admin) | `Admin-0002!` | Also token limits, pause chat, unlock sign-in, delete conversations |

All logins: [backend/data/seed/demo_accounts.md](backend/data/seed/demo_accounts.md).

## Where to read what

| Read | For |
|---|---|
| This README | What it is, the demo, quick start, results |
| [GUIDE.md](GUIDE.md) | Step by step: run locally, secrets, deploy to AWS, stop / start / destroy, sharing, troubleshooting |
| [docs/architecture.md](docs/architecture.md) | How it works: the agent, RAG, memory, resilience, observability, guardrails, local and cloud architecture |
| [docs/data-model.md](docs/data-model.md) | Tables, demo scenarios, how the data is loaded |
| [Terraform/README.md](Terraform/README.md) | The AWS resources, why this shape, costs |
| [backend/evals/README.md](backend/evals/README.md) | What the evaluations measure; results in `backend/evals/reports/latest.md` |

| Folder | What it is |
|---|---|
| `frontend/` | Next.js app: sign-in, chat with live steps, voice mode, observability drawer, support Desk |
| `backend/` | FastAPI + LangGraph agent, store data and rules, policy search, tracing, evaluations |
| `infra/` | Docker Compose for local PostgreSQL + pgvector and self-hosted Langfuse |
| `Terraform/` | AWS: CloudFront + S3, Lambda, Aurora Serverless v2 + pgvector, Langfuse on EC2 on demand; deploy scripts |
| `docs/` | Architecture and data model |

## Quick start (local)

You need [uv](https://docs.astral.sh/uv/), Node.js 20+, Docker Desktop and a Gemini API key.

```powershell
.\setup.ps1 -Langfuse                     # macOS/Linux: ./setup.sh --langfuse
# put your key in backend\.env:  LLM_API_KEY=...
cd backend;  uv run uvicorn app.main:app --reload --loop asyncio:SelectorEventLoop   # API on :8000
cd frontend; npm run dev                                                           # app on http://localhost:3000
```

The setup script generates local passwords, starts PostgreSQL + pgvector and Langfuse (http://localhost:3001) in
Docker, writes `backend/.env`, installs packages and loads the demo data. Details: [GUIDE.md](GUIDE.md) section 1.

## How it works

- **Agent:** a LangGraph loop (model ⇄ 8 tools). The model picks the tool; the tool applies the store's rules and
  only ever sees the signed-in customer. Cancellations and returns become confirmation cards; nothing changes
  until the customer clicks Confirm.
- **Policy search (RAG):** hybrid search, embeddings (`gemini-embedding-001`) in pgvector plus BM25 keywords,
  merged by rank, with a similarity gate so unanswerable questions get "not covered, shall I pass this to a person?".
- **Grounding check:** a second model checks every answer against what the tools returned; an unsupported answer
  is withheld.
- **Voice:** Moonshine speech-to-text and text-to-speech run in the browser (WebAssembly): live transcript,
  waveform, and barge-in (speaking over the agent stops it).
- **Memory:** one LangGraph thread per chat, shared by typed and spoken turns, stored in PostgreSQL.
- **Observability:** every turn's model calls, prompts, tool calls, timings, tokens and cost in the in-app drawer,
  and in self-hosted Langfuse.
- **Resilience:** a backup model on another provider, tool retries, keyword-only search fallback, chaos switches
  to show each failure. If no model answers at all, the message becomes a ticket for a person.
- **Limits:** per customer 100,000 tokens and 200 messages a day, 20 a minute, 300 words per message; a daily
  spend cap for the whole app.
- **Desk console** (staff only): tickets, every conversation with its cost, writing to a customer, per-customer
  usage and limits, an audit log.

## Models and cost

| Role | Model | Price per 1M tokens (input / output) |
|---|---|---|
| Agent | Gemini `gemini-3.8-flash` (Google AI) | $0.75 / $3.75 |
| Backup (main model fails) | `gpt-oss-120b` on Amazon Bedrock | $0.15 / $0.60 |
| Grounding check | Gemini `gemini-3.5-flash-lite` | $0.30 / $2.50 |
| Policy embeddings | Gemini `gemini-embedding-001` | $0.15 |

An answer costs about $0.003. gpt-oss-120b is about 5x cheaper, but as the main agent it passed 20 of the 29
evaluation conversations (Gemini: 29/29), so it is the backup: on a different provider, a Gemini outage doesn't
take both down. Prices and models are settings (`MODEL_PRICES`, `LLM_MODEL`, `FALLBACK_PROVIDER`...).

## Evaluations

```powershell
cd backend; uv run python -m evals.run all
```

Latest full run ([backend/evals/reports/latest.md](backend/evals/reports/latest.md), PostgreSQL + pgvector, prompt `system_v4`):

| Suite | Result |
|---|---|
| Policy search, hybrid | right section in the top 3 for 88% of questions; 100% of off-topic questions rejected |
| Policy search, keyword only (fallback) | top 3: 50% |
| Grounding judge | 12/12: all true replies allowed, all invented facts caught |
| Agent, 29 conversations, Gemini | 29/29: tool choice, confirm/ticket outcome, no data leaks and grounding all 100% |
| Agent, 29 conversations, gpt-oss-120b (Bedrock) | 20/29 (missed tool calls and follow-ups; [report](backend/evals/reports/gpt-oss-120b-agent-run.md)); used as the backup only |

## AWS: deploy and operate

From the `Terraform` folder, with `$env:AWS_PROFILE` set to the deploy user's profile:

| Command | What it does |
|---|---|
| `.\deploy.ps1` | Creates everything and uploads both apps (first time, or after infrastructure changes) |
| `.\deploy.ps1 -SkipInfra` | Ships new code; same URL, data kept |
| `.\langfuse.ps1 on` / `off` / `status` | Runs Langfuse only when needed (it bills by the hour) |
| `.\reset-demo.ps1` | Puts the hosted demo back to its starting data |
| `.\destroy.ps1` | Deletes everything; `.\deploy.ps1` recreates it with a **new** URL |

The same operations run from the GitHub website: **Actions → AWS → Run workflow** (destroy waits for approval).
Idle cost is about $10-12 a month: the backend and database cost nothing without traffic. Full steps,
domain names and GitHub setup: [GUIDE.md](GUIDE.md) sections 3-6.

## CI

Every push runs `.github/workflows/ci.yml`: backend tests, frontend type-check and build, Terraform checks.
Pushes don't change the live site; deploying is a deliberate step (`deploy.ps1`, or the AWS workflow).
