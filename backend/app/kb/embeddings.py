"""Turns text into vectors for meaning-based search."""

import hashlib
import math
from functools import lru_cache

from app.kb.text import words
from app.settings import settings


class FakeEmbedder:
    """No API calls: each word is hashed into a slot. Similar wording gives similar vectors."""

    def __init__(self, dimensions: int):
        self.dimensions = dimensions

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in words(text):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dimensions] += 1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class GeminiEmbedder:
    def __init__(self):
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        self.model = GoogleGenerativeAIEmbeddings(model=settings.embedding_model,
                                                  google_api_key=settings.llm_api_key)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.model.embed_documents(texts, task_type="RETRIEVAL_DOCUMENT",
                                          output_dimensionality=settings.embedding_dimensions)

    def embed_query(self, text: str) -> list[float]:
        return self.model.embed_query(text, task_type="RETRIEVAL_QUERY",
                                      output_dimensionality=settings.embedding_dimensions)


@lru_cache(maxsize=1)
def embedder():
    if settings.embedding_provider == "fake":
        return FakeEmbedder(settings.embedding_dimensions)
    if settings.embedding_provider == "gemini":
        return GeminiEmbedder()
    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {settings.embedding_provider}")


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
