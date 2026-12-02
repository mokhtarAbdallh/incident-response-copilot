"""Text -> vector. Local sentence-transformers model, no API cost.

Vectors are L2-normalised, so cosine similarity == dot product and pgvector's cosine
distance (`<=>`) = 1 - cosine similarity.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import cached_property
from typing import Protocol

import numpy as np

from irc.common.config import get_settings


class Embedder(Protocol):
    def embed(self, texts: Sequence[str]) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or get_settings().embedding_model

    @cached_property
    def model(self):  # loaded on first use: importing torch is slow
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(self.model_name)

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        vecs = self.model.encode(list(texts), normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vecs, dtype=np.float32)


class CrossEncoderReranker:
    """Reads (query, passage) TOGETHER and outputs a relevance score.

    Bi-encoder (embeddings): query and passage are encoded separately -> fast, precomputable,
    but the model never sees them side by side. Cross-encoder: one forward pass per pair ->
    more accurate, but too slow to run over the whole corpus. So: retrieve top-N cheaply,
    then rerank only those N.
    """

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or get_settings().reranker_model

    @cached_property
    def model(self):
        from sentence_transformers import CrossEncoder

        return CrossEncoder(self.model_name)

    def scores(self, query: str, passages: Sequence[str]) -> np.ndarray:
        return np.asarray(self.model.predict([(query, p) for p in passages]), dtype=np.float32)
