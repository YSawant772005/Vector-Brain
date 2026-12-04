"""384-dimensional text embedding service powered by FastEmbed."""

from __future__ import annotations

import threading
from typing import Any

from app.config import settings


class EmbeddingService:
    """Lazy singleton wrapper around fastembed.TextEmbedding."""

    def __init__(
        self,
        model_name: str | None = None,
        expected_dim: int | None = None,
    ) -> None:
        self.model_name = model_name or settings.embedding_model
        self.expected_dim = expected_dim or settings.embedding_dim
        self._model: Any = None
        self._lock = threading.Lock()

    def _get_model(self) -> Any:
        """Load the FastEmbed model on first use in a thread-safe manner."""
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from fastembed import TextEmbedding

                    self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized embedding vectors for a batch of texts."""
        if not texts:
            return []

        model = self._get_model()
        vectors: list[list[float]] = []
        for raw_vec in model.embed(texts):
            vec = [float(x) for x in raw_vec]
            if len(vec) != self.expected_dim:
                raise ValueError(
                    f"Expected {self.expected_dim}-dim embedding from {self.model_name}, got {len(vec)}"
                )
            vectors.append(vec)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        """Generate an embedding vector for a single search query."""
        cleaned = text.strip()
        if not cleaned:
            raise ValueError("Query text must not be empty")
        return self.embed_texts([cleaned])[0]


embedding_service = EmbeddingService()
