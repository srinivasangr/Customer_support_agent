"""Fills policy_chunks: one row per policy section, with its embedding.

Embeddings are cached in data/policy_embeddings.json by content, so re-seeding only calls the
embedding API for sections that changed.
"""

import hashlib
import json

from app.db import engine, run, transaction
from app.kb.embeddings import embedder
from app.kb.search import Passage, load_passages
from app.settings import DATA_DIR, settings

CACHE_FILE = DATA_DIR / "policy_embeddings.json"


def _content_hash(p: Passage) -> str:
    return hashlib.sha256(f"{p.title}\n{p.section}\n{p.text}".encode()).hexdigest()[:16]


def _document(p: Passage) -> str:
    return f"{p.source}\n{p.text}"


def _embeddings(passages: list[Passage]) -> list[list[float]]:
    if settings.embedding_provider == "fake":
        return embedder().embed_documents([_document(p) for p in passages])

    model_key = f"{settings.embedding_provider}:{settings.embedding_model}:{settings.embedding_dimensions}"
    cache = json.loads(CACHE_FILE.read_text(encoding="utf-8")) if CACHE_FILE.exists() else {}
    vectors = cache.get(model_key, {})
    missing = [p for p in passages if _content_hash(p) not in vectors]
    if missing:
        fresh = embedder().embed_documents([_document(p) for p in missing])
        vectors.update({_content_hash(p): [round(x, 6) for x in v] for p, v in zip(missing, fresh)})
    current = {_content_hash(p) for p in passages}
    kept = {h: v for h, v in vectors.items() if h in current}
    if kept != cache.get(model_key):   # written only when it changed: on Lambda the disk is read-only
        cache[model_key] = kept
        CACHE_FILE.write_text(json.dumps(cache), encoding="utf-8")
    return [kept[_content_hash(p)] for p in passages]


def build_index() -> int:
    passages = load_passages()
    vectors = _embeddings(passages)
    value = "CAST(:embedding AS vector)" if engine.dialect.name == "postgresql" else ":embedding"
    with transaction() as conn:
        run(conn, "DELETE FROM policy_chunks")
        for p, vector in zip(passages, vectors):
            run(conn, "INSERT INTO policy_chunks (id, doc_id, title, section, text, content_hash, embedding) "
                      f"VALUES (:id, :doc_id, :title, :section, :text, :hash, {value})",
                id=p.id, doc_id=p.doc_id, title=p.title, section=p.section, text=p.text,
                hash=_content_hash(p), embedding=json.dumps(vector))
    return len(passages)
