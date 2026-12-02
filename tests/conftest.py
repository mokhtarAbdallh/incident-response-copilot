"""Shared test helpers."""

import hashlib

import numpy as np
import pytest

FAKE_DIM = 16


class FakeEmbedder:
    """Bag-of-words hashed into 16 dims, normalised. Same words -> close vectors.

    Deterministic and instant, so integration tests exercise pgvector + search logic
    without loading a 90 MB model.
    """

    def embed(self, texts):
        out = np.zeros((len(texts), FAKE_DIM), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in text.lower().split():
                out[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % FAKE_DIM] += 1
        return out / np.clip(np.linalg.norm(out, axis=1, keepdims=True), 1e-9, None)


@pytest.fixture(scope="session")
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()
