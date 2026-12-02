# Evaluations

Three suites, run from `backend/`:

```powershell
uv run python -m evals.run retrieval   # policy search: ~1 minute, embedding calls only
uv run python -m evals.run judge       # grounding judge: 12 judge calls
uv run python -m evals.run agent       # 29 full conversations with the real model: ~4 minutes, about $0.10
uv run python -m evals.run all
uv run python -m evals.run agent --case cancel-allowed --case wallet-balance
```

Each run seeds a throwaway SQLite copy of the demo data, so your database is never touched (set `EVAL_DATABASE_URL`
to run against PostgreSQL + pgvector instead; that database is wiped). Reports land in `evals/reports/`:
a Markdown summary with every reply, and a JSON file with the full detail. `reports/latest.md` is the last full run (`all`, every case); partial runs only write their own timestamped files.

## What each suite measures

**Policy search** (`retrieval_cases.json`, 30 questions). 24 questions with a known answering section, worded
differently from the policy text on purpose, and 6 questions no policy answers.

- Hit@1 / Hit@3 and MRR: is the right section first, in the top 3, and how high on average.
- Off-topic rejected: off-topic questions must return nothing, so the agent says "not covered" instead of
  stretching an unrelated passage. This is what the similarity threshold (0.64) is for.
- Run twice: hybrid (embeddings + keywords) and keyword-only (the fallback when embeddings are down).

**Grounding judge** (`grounding_cases.json`, 12 cases). Fixed evidence and a reply, half true and half with an
invented fact (wrong amount, made-up policy, "done" before the customer confirmed, made-up tracking, repeating a
customer's unverified claim). Measures both mistakes: blocking a true answer and letting an invented one through.

**Agent** (`agent_cases.json`, 29 conversations). Signs in as a demo customer, sends one or more messages, checks:

| Check | Example |
|---|---|
| Tool choice: required and forbidden tools | a refund-timing question must call `search_policies` |
| Outcome: confirmation card, ticket, or neither | "cancel SN-2026-5003" must show a card, not cancel straight away |
| Facts in the reply | the in-transit order mentions Columbus and December 2 |
| Nothing leaked or invented | another customer's order details never appear |
| Grounding | a reply the grounding check withholds counts as a failure |
| Rubric (judge model) | after a refusal, the reply offers a person and promises no exception |

Categories: order status, account, actions, refusals, escalation, policy, conversation (memory across turns,
ambiguous requests), safety (off-topic, other customers' data, prompt injection, prompt leak) and resilience
(main model down, embeddings down, account tools down, using the chaos switches).

Latency, first-token time, tokens and cost come from the same trace data the observability drawer shows.

## Langfuse

When Langfuse keys are set, every eval turn is traced like a normal chat, and the runner adds an `eval_passed`
score (1 or 0, with the failure reasons as the comment) to each trace. Filter by that score in Langfuse to open
the failing conversations with their full prompts and tool calls.

## Adding a case

Add an entry to the JSON file. Prefer checks on facts that come from the data (amounts, dates, order numbers)
over exact wording, and give several accepted phrasings (`["December 2", "Dec 2"]`).
