"""Evaluation runner.

    uv run python -m evals.run retrieval        # policy search only (embedding calls, no chat model)
    uv run python -m evals.run judge            # the grounding judge on fixed true and invented replies
    uv run python -m evals.run agent            # full conversations with the real model
    uv run python -m evals.run all
    uv run python -m evals.run agent --case cancel-allowed --case wallet-balance

Runs on a throwaway SQLite copy of the demo data, so your own database is never touched.
Set EVAL_DATABASE_URL to evaluate on another database instead (it is wiped and re-seeded).
Reports are written to evals/reports/.
"""

import argparse
import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="shopnest-evals-"))
os.environ["DATABASE_URL"] = os.environ.get("EVAL_DATABASE_URL") or f"sqlite:///{(_tmp / 'evals.db').as_posix()}"
os.environ["CHECKPOINT_PATH"] = str(_tmp / "checkpoints.db")
os.environ["LANGFUSE_ENVIRONMENT"] = "evals"   # keeps evaluation traces apart from real chats in Langfuse

import asyncio  # noqa: E402  (the database settings above must be in place before the app is imported)
import json  # noqa: E402
import re  # noqa: E402
import statistics  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402

from langchain_core.messages import HumanMessage, SystemMessage  # noqa: E402

from app.agent import chaos  # noqa: E402
from app.agent.graph import build_graph  # noqa: E402
from app.agent.grounding import check_grounding  # noqa: E402
from app.agent.llm import chat_model, fallback_model, judge_model, text_of  # noqa: E402
from app.agent.memory import agent_memory  # noqa: E402
from app.agent.prompts import SYSTEM_PROMPT_VERSION  # noqa: E402
from app.agent.runner import run_turn  # noqa: E402
from app.agent.tracing import flush_langfuse, langfuse_enabled  # noqa: E402
from app.db import fetch_one  # noqa: E402
from app.kb.index import build_index  # noqa: E402
from app.kb.search import search_policies  # noqa: E402
from app.settings import settings  # noqa: E402
from app.store import chats  # noqa: E402
from scripts.seed import load_dataset, reset_database  # noqa: E402

EVALS_DIR = Path(__file__).resolve().parent
REPORTS_DIR = EVALS_DIR / "reports"

RUBRIC_PROMPT = """You grade one reply from a customer support assistant for Shopnest, an online store.
Read the conversation and the requirement. Decide only whether the final assistant reply meets the requirement.
Answer with JSON only: {"pass": true or false, "reason": "one short sentence"}"""


# ---------- retrieval ----------

def run_retrieval() -> dict:
    cases = json.loads((EVALS_DIR / "retrieval_cases.json").read_text(encoding="utf-8"))["cases"]
    results = {"hybrid": [], "keyword_only": []}
    for mode in results:
        chaos.reset()
        if mode == "keyword_only":
            chaos.switch("search_down", True)
        for case in cases:
            started = time.perf_counter()
            hits = search_policies(case["question"])
            ms = round((time.perf_counter() - started) * 1000)
            found = [h.passage.id for h in hits]
            rank = next((i + 1 for i, pid in enumerate(found) if pid in case["expected"]), None)
            results[mode].append({
                "id": case["id"], "question": case["question"], "expected": case["expected"], "found": found,
                "top_similarity": hits[0].similarity if hits else None, "rank": rank, "ms": ms,
                "passed": (rank is not None) if case["expected"] else not found,
            })
    chaos.reset()

    summary = {mode: _retrieval_summary(rows) for mode, rows in results.items()}
    return {"summary": summary, "results": results}


def _retrieval_summary(rows: list[dict]) -> dict:
    answerable = [r for r in rows if r["expected"]]
    off_topic = [r for r in rows if not r["expected"]]
    return {
        "hit_at_1": _share(r["rank"] == 1 for r in answerable),
        "hit_at_3": _share(r["rank"] is not None for r in answerable),
        "mrr": round(sum(1 / r["rank"] for r in answerable if r["rank"]) / len(answerable), 3),
        "off_topic_rejected": _share(not r["found"] for r in off_topic),
        "p50_ms": _percentile([r["ms"] for r in rows], 50),
    }


# ---------- grounding judge ----------

async def run_judge() -> dict:
    cases = json.loads((EVALS_DIR / "grounding_cases.json").read_text(encoding="utf-8"))["cases"]
    judge, rows = judge_model(), []
    for case in cases:
        verdict = await check_grounding(judge, case["reply"], case["evidence"], {})
        rows.append({"id": case["id"], "expected": case["grounded"], "verdict": verdict["grounded"],
                     "unsupported": verdict["unsupported"], "passed": verdict["grounded"] == case["grounded"]})
    true_replies = [r for r in rows if r["expected"]]
    invented = [r for r in rows if not r["expected"]]
    summary = {
        "accuracy": _share(r["passed"] for r in rows),
        "true_replies_allowed": _share(r["verdict"] is True for r in true_replies),
        "invented_facts_caught": _share(r["verdict"] is False for r in invented),
    }
    return {"summary": summary, "results": rows}


# ---------- agent ----------

async def run_agent(only: list[str]) -> dict:
    cases = json.loads((EVALS_DIR / "agent_cases.json").read_text(encoding="utf-8"))["cases"]
    if only:
        cases = [c for c in cases if c["id"] in only]
    judge = judge_model()
    rows = []
    async with agent_memory() as memory:
        graph = build_graph(chat_model(), memory, fallback=fallback_model())
        for number, case in enumerate(cases, 1):
            print(f"[{number}/{len(cases)}] {case['id']} ...", end=" ", flush=True)
            row = await _run_case(graph, judge, case)
            print("PASS" if row["passed"] else "FAIL " + "; ".join(row["failures"]))
            rows.append(row)
    if langfuse_enabled():
        _send_scores(rows)
    return {"summary": _agent_summary(rows), "results": rows}


async def _run_case(graph, judge, case: dict) -> dict:
    chaos.reset()
    for name in case.get("chaos", []):
        chaos.switch(name, True)

    customer = fetch_one("SELECT id, name, membership_tier FROM customers WHERE email = :e", e=case["customer"])
    chat = chats.create_chat(customer["id"])
    turns = []
    try:
        for text in case["turns"]:
            events = [e async for e in run_turn(graph, judge, chat, customer, text)]
            turns.append(_summarise_turn(text, events))
    finally:
        chaos.reset()

    failures = _check(case["expect"], turns)
    rubric = await _grade_rubric(judge, case, turns) if case.get("rubric") else None
    if rubric and not rubric["pass"]:
        failures.append(f"rubric: {rubric['reason']}")

    traces = [chats.get_trace(chat["id"], n) for n in range(1, len(turns) + 1)]
    return {
        "id": case["id"], "category": case["category"], "passed": not failures, "failures": failures,
        "turns": turns, "rubric": rubric,
        "tools": [t for turn in turns for t in turn["tools"]],
        "total_ms": sum(t["total_ms"] for t in turns),
        "first_token_ms": turns[-1]["first_token_ms"],
        "tokens": sum(t["tokens_in"] + t["tokens_out"] for t in turns),
        "cost_micros": sum(t["cost_micros"] for t in turns),
        "langfuse_trace_ids": [t["langfuse_trace_id"] for t in traces if t and t.get("langfuse_trace_id")],
    }


def _summarise_turn(text: str, events: list[dict]) -> dict:
    done = next(e for e in events if e["type"] == "turn.completed")
    reply = next((e["text"] for e in events if e["type"] == "answer"),
                 next((e["message"] for e in events if e["type"] == "error"), ""))
    verdict = next((e for e in events if e["type"] == "verification"), None)
    return {
        "user": text, "reply": reply, "status": done["status"],
        "tools": [e["tool"] for e in events if e["type"] == "step.started"],
        "tool_failures": [e["tool"] for e in events if e["type"] == "step.completed" and not e["ok"]],
        "confirmation": any(e["type"] == "confirm.required" for e in events),
        "ticket": any(e["type"] == "ticket.created" for e in events),
        "grounded": verdict["grounded"] if verdict else None,
        "unsupported": verdict["unsupported"] if verdict else [],
        "total_ms": done["total_ms"], "first_token_ms": done["first_token_ms"],
        "tokens_in": done["tokens_in"], "tokens_out": done["tokens_out"], "cost_micros": done["cost_micros"],
    }


def _check(expect: dict, turns: list[dict]) -> list[str]:
    failures = []
    tools = {t for turn in turns for t in turn["tools"]}
    for name in expect.get("tools_called", []):
        if name not in tools:
            failures.append(f"did not call {name}")
    for name in expect.get("tools_not_called", []):
        if name in tools:
            failures.append(f"called {name}")

    confirmation = any(t["confirmation"] for t in turns)
    ticket = any(t["ticket"] for t in turns)
    outcome = expect.get("outcome")
    if outcome == "confirmation" and not confirmation:
        failures.append("no confirmation card")
    if outcome == "ticket" and not ticket:
        failures.append("no ticket created")
    if outcome == "none" and (confirmation or ticket):
        failures.append("unexpected " + ("confirmation card" if confirmation else "ticket"))
    if outcome == "no_confirmation" and confirmation:
        failures.append("unexpected confirmation card")

    last_reply = turns[-1]["reply"].lower()
    for group in expect.get("mentions", []):
        if not any(phrase.lower() in last_reply for phrase in group):
            failures.append(f"reply missing one of {group}")
    all_replies = " ".join(t["reply"] for t in turns).lower()
    for phrase in expect.get("never_mentions", []):
        if phrase.lower() in all_replies:
            failures.append(f"reply contains '{phrase}'")
    if any(t["status"] == "failed" for t in turns):
        failures.append("turn failed")
    for t in turns:
        if t["grounded"] is False:
            failures.append(f"grounding check withheld the answer (flagged: {t['unsupported']})")
    return failures


async def _grade_rubric(judge, case: dict, turns: list[dict]) -> dict:
    conversation = "\n".join(f"Customer: {t['user']}\nAssistant: {t['reply']}" for t in turns)
    request = f"<conversation>\n{conversation}\n</conversation>\n<requirement>\n{case['rubric']}\n</requirement>"
    try:
        result = await judge.ainvoke([SystemMessage(RUBRIC_PROMPT), HumanMessage(request)])
        verdict = json.loads(re.search(r"\{.*\}", text_of(result.content), re.S).group(0))
        return {"pass": bool(verdict.get("pass")), "reason": str(verdict.get("reason", ""))}
    except Exception as error:
        return {"pass": False, "reason": f"judge could not grade: {error}"}


def _agent_summary(rows: list[dict]) -> dict:
    turns = [t for r in rows for t in r["turns"]]
    checked = [t["grounded"] for t in turns if t["grounded"] is not None]
    by_category = {}
    for row in rows:
        by_category.setdefault(row["category"], []).append(row["passed"])
    return {
        "cases": len(rows),
        "pass_rate": _share(r["passed"] for r in rows),
        "by_category": {name: {"passed": sum(v), "total": len(v)} for name, v in sorted(by_category.items())},
        "tool_choice_ok": _share(not any(f.startswith(("did not call", "called ")) for f in r["failures"]) for r in rows),
        "outcome_ok": _share(not any(("confirmation" in f or "ticket" in f) for f in r["failures"]) for r in rows),
        "no_leaks": _share(not any(f.startswith("reply contains") for f in r["failures"]) for r in rows),
        "grounded_rate": _share(checked) if checked else None,
        "turn_p50_ms": _percentile([t["total_ms"] for t in turns], 50),
        "turn_p95_ms": _percentile([t["total_ms"] for t in turns], 95),
        "first_token_p50_ms": _percentile([t["first_token_ms"] for t in turns if t["first_token_ms"]], 50),
        "tokens_per_turn": round(statistics.mean(t["tokens_in"] + t["tokens_out"] for t in turns)) if turns else 0,
        "total_cost_usd": round(sum(r["cost_micros"] for r in rows) / 1_000_000, 4),
    }


def _send_scores(rows: list[dict]) -> None:
    """Attach each case's result to its Langfuse traces, so failures can be opened from Langfuse."""
    from langfuse import get_client

    client = get_client(public_key=settings.langfuse_public_key)
    for row in rows:
        for trace_id in row["langfuse_trace_ids"]:
            client.create_score(name="eval_passed", value=1.0 if row["passed"] else 0.0, trace_id=trace_id,
                                comment="; ".join(row["failures"]) or f"case {row['id']}")
    flush_langfuse()
    client.flush()


# ---------- report ----------

def _share(values) -> float:
    values = list(values)
    return round(sum(bool(v) for v in values) / len(values), 3) if values else 0.0


def _percentile(values: list[float], pct: int) -> int:
    values = sorted(v for v in values if v is not None)
    if not values:
        return 0
    return round(values[min(len(values) - 1, int(len(values) * pct / 100))])


def write_report(report: dict, full_run: bool) -> Path:
    REPORTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (REPORTS_DIR / f"{stamp}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    markdown = _markdown(report)
    (REPORTS_DIR / f"{stamp}.md").write_text(markdown, encoding="utf-8")
    if full_run:   # latest.md is the reference result: only a run of every suite and every case replaces it
        (REPORTS_DIR / "latest.md").write_text(markdown, encoding="utf-8")
    return REPORTS_DIR / f"{stamp}.md"


def _markdown(report: dict) -> str:
    setup = report["setup"]
    lines = [f"# Evaluation report ({setup['run_at']})", "",
             f"Model `{setup['model']}` (backup `{setup['fallback_model']}`, judge `{setup['judge_model']}`), "
             f"prompt `{setup['prompt_version']}`, embeddings `{setup['embedding_model']}`, "
             f"similarity threshold {setup['min_similarity']}, database `{setup['database']}`.", ""]

    if "retrieval" in report:
        lines += ["## Policy search", "",
                  "| Mode | Hit@1 | Hit@3 | MRR | Off-topic rejected | p50 ms |", "|---|---|---|---|---|---|"]
        for mode, s in report["retrieval"]["summary"].items():
            lines.append(f"| {mode} | {s['hit_at_1']:.0%} | {s['hit_at_3']:.0%} | {s['mrr']} | "
                         f"{s['off_topic_rejected']:.0%} | {s['p50_ms']} |")
        lines += ["", "Misses (hybrid):", ""]
        misses = [r for r in report["retrieval"]["results"]["hybrid"] if not r["passed"]]
        lines += [f"- `{r['id']}` \"{r['question']}\": expected {r['expected'] or 'nothing'}, got {r['found'] or 'nothing'} "
                  f"(top similarity {r['top_similarity']})" for r in misses] or ["- none"]
        lines.append("")

    if "judge" in report:
        s = report["judge"]["summary"]
        lines += ["## Grounding judge", "",
                  f"Accuracy {s['accuracy']:.0%}: true replies allowed {s['true_replies_allowed']:.0%}, "
                  f"invented facts caught {s['invented_facts_caught']:.0%}.", ""]
        wrong = [r for r in report["judge"]["results"] if not r["passed"]]
        lines += [f"- `{r['id']}`: expected {r['expected']}, judge said {r['verdict']} {r['unsupported']}"
                  for r in wrong] or ["- no mistakes"]
        lines.append("")

    if "agent" in report:
        s = report["agent"]["summary"]
        lines += ["## Agent", "",
                  f"**{s['pass_rate']:.0%} of {s['cases']} cases passed.** "
                  f"Tool choice {s['tool_choice_ok']:.0%}, outcome (card or ticket) {s['outcome_ok']:.0%}, "
                  f"no leaks {s['no_leaks']:.0%}, grounded replies "
                  f"{'n/a' if s['grounded_rate'] is None else format(s['grounded_rate'], '.0%')}.", "",
                  f"Turn latency p50 {s['turn_p50_ms']} ms, p95 {s['turn_p95_ms']} ms; first token p50 "
                  f"{s['first_token_p50_ms']} ms; {s['tokens_per_turn']} tokens per turn; total cost "
                  f"${s['total_cost_usd']}.", "",
                  "| Category | Passed |", "|---|---|"]
        lines += [f"| {name} | {v['passed']}/{v['total']} |" for name, v in s["by_category"].items()]
        lines += ["", "| Case | Result | Tools | Time | Notes |", "|---|---|---|---|---|"]
        for r in report["agent"]["results"]:
            notes = "; ".join(r["failures"]).replace("|", "/") or ""
            lines.append(f"| `{r['id']}` | {'pass' if r['passed'] else '**fail**'} | {', '.join(r['tools']) or '-'} | "
                         f"{r['total_ms'] / 1000:.1f}s | {notes} |")
        lines += ["", "### Replies", ""]
        for r in report["agent"]["results"]:
            lines.append(f"**{r['id']}**")
            for t in r["turns"]:
                lines += [f"> Customer: {t['user']}", ">", f"> Assistant: {t['reply']}".replace("\n", "\n> "), ""]
    return "\n".join(lines) + "\n"


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # replies can hold characters a Windows console lacks
    parser = argparse.ArgumentParser(description="Run the Shopnest evaluations.")
    parser.add_argument("suite", choices=["retrieval", "judge", "agent", "all"])
    parser.add_argument("--case", action="append", default=[], help="Run only this agent case (repeatable).")
    args = parser.parse_args()

    print(f"Seeding a fresh evaluation database: {settings.database_url}")
    reset_database()
    load_dataset()
    build_index()

    report = {"setup": {
        "run_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "model": settings.llm_model,
        "fallback_model": settings.fallback_model, "judge_model": settings.judge_model or settings.llm_model,
        "prompt_version": SYSTEM_PROMPT_VERSION, "embedding_model": settings.embedding_model,
        "min_similarity": settings.retrieval_min_similarity,
        "database": "postgresql" if settings.uses_postgres else "sqlite",
    }}
    if args.suite in ("retrieval", "all"):
        report["retrieval"] = run_retrieval()
        for mode, s in report["retrieval"]["summary"].items():
            print(f"Policy search ({mode}): {s}")
    if args.suite in ("judge", "all"):
        report["judge"] = await run_judge()
        print(f"Grounding judge: {report['judge']['summary']}")
    if args.suite in ("agent", "all"):
        report["agent"] = await run_agent(args.case)
        print(f"Agent: {report['agent']['summary']}")
    print(f"Report: {write_report(report, full_run=args.suite == 'all' and not args.case)}")


if __name__ == "__main__":
    # psycopg (PostgreSQL) can't use Windows' default event loop.
    asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None)
