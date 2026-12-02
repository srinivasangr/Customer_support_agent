"""Hybrid policy search: meaning (embeddings, pgvector) plus keywords (BM25), merged by rank."""

import json
import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.agent import chaos
from app.db import fetch_all
from app.kb.embeddings import cosine, embedder
from app.kb.text import words
from app.settings import DATA_DIR, settings

log = logging.getLogger(__name__)

POLICY_DIR = DATA_DIR / "policies"
CANDIDATES = 10
RANK_SMOOTHING = 60
KEYWORD_MIN_SCORE = 2.0      # used alone when meaning-based search is unavailable
KEYWORD_STRONG_SCORE = 4.0   # an exact-word match this strong counts even with low similarity


@dataclass(frozen=True)
class Passage:
    doc_id: str
    title: str
    section: str
    text: str

    @property
    def id(self) -> str:
        return f"{self.doc_id}#{re.sub(r'[^a-z0-9]+', '-', self.section.lower()).strip('-')}"

    @property
    def source(self) -> str:
        return f"{self.title} > {self.section}"


@dataclass(frozen=True)
class Hit:
    passage: Passage
    similarity: float
    keyword_score: float


def load_passages(folder: Path = POLICY_DIR) -> list[Passage]:
    passages = []
    for path in sorted(folder.glob("*.md")):
        title, section, lines = "", "", []
        for line in path.read_text(encoding="utf-8").splitlines() + ["## "]:
            if line.startswith("# "):
                title = line[2:].strip()
            elif line.startswith("## "):
                if section and lines:
                    passages.append(Passage(path.stem, title, section, " ".join(lines)))
                section, lines = line[3:].strip(), []
            elif line.strip():
                lines.append(line.strip())
    return passages


class KeywordIndex:
    """BM25 over the passages."""

    def __init__(self, passages: list[Passage], k1: float = 1.5, b: float = 0.75):
        self.passages, self.k1, self.b = passages, k1, b
        docs = [words(f"{p.title} {p.section} {p.text}") for p in passages]
        self.lengths = [len(d) for d in docs]
        self.average_length = sum(self.lengths) / len(docs)
        self.counts = [Counter(d) for d in docs]
        frequency = Counter(word for d in docs for word in set(d))
        self.idf = {w: math.log(1 + (len(docs) - f + 0.5) / (f + 0.5)) for w, f in frequency.items()}

    def scores(self, query: str) -> dict[str, float]:
        query_words, result = words(query), {}
        for passage, counts, length in zip(self.passages, self.counts, self.lengths):
            score = 0.0
            for word in query_words:
                tf = counts.get(word, 0)
                if tf:
                    norm = tf + self.k1 * (1 - self.b + self.b * length / self.average_length)
                    score += self.idf[word] * tf * (self.k1 + 1) / norm
            if score > 0:
                result[passage.id] = score
        return dict(sorted(result.items(), key=lambda item: item[1], reverse=True)[:CANDIDATES])


@lru_cache(maxsize=1)
def _passages() -> dict[str, Passage]:
    return {p.id: p for p in load_passages()}


@lru_cache(maxsize=1)
def _keyword_index() -> KeywordIndex:
    return KeywordIndex(list(_passages().values()))


def _similarities(query: str) -> dict[str, float]:
    chaos.check_search()
    vector = embedder().embed_query(query)
    if settings.uses_postgres:
        rows = fetch_all(
            "SELECT id, 1 - (embedding <=> CAST(:v AS vector)) AS similarity FROM policy_chunks "
            "ORDER BY embedding <=> CAST(:v AS vector) LIMIT :n", v=json.dumps(vector), n=CANDIDATES)
        return {r["id"]: float(r["similarity"]) for r in rows}
    rows = fetch_all("SELECT id, embedding FROM policy_chunks")
    scored = [(r["id"], cosine(vector, json.loads(r["embedding"]))) for r in rows]
    return dict(sorted(scored, key=lambda item: item[1], reverse=True)[:CANDIDATES])


def _rank_score(passage_id: str, *rankings: list[str]) -> float:
    return sum(1 / (RANK_SMOOTHING + r.index(passage_id) + 1) for r in rankings if passage_id in r)


def search_policies(query: str, limit: int = 3) -> list[Hit]:
    keyword = _keyword_index().scores(query)
    try:
        similarity = _similarities(query)
    except Exception as error:
        log.warning("Meaning-based search failed (%s); using keyword search only", error)
        similarity = {}

    rankings = [list(similarity), list(keyword)]
    candidates = sorted(set(similarity) | set(keyword), key=lambda i: _rank_score(i, *rankings), reverse=True)
    hits = [Hit(_passages()[i], round(similarity.get(i, 0.0), 3), round(keyword.get(i, 0.0), 2))
            for i in candidates if i in _passages()]
    if similarity:
        relevant = [h for h in hits if h.similarity >= settings.retrieval_min_similarity
                    or h.keyword_score >= KEYWORD_STRONG_SCORE]
    else:
        relevant = [h for h in hits if h.keyword_score >= KEYWORD_MIN_SCORE]
    return relevant[:limit]


def keyword_search(query: str, limit: int = 1) -> list[Hit]:
    """Keyword search alone: needs no network, so it still works when every model API is down."""
    scores = _keyword_index().scores(query)
    return [Hit(_passages()[i], 0.0, round(score, 2)) for i, score in scores.items()
            if score >= KEYWORD_STRONG_SCORE][:limit]
