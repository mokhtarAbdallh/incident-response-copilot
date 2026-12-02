"""Integration: real pgvector, fake embeddings (fast, deterministic). Needs `make up`."""

import hashlib

import numpy as np
import pytest

from irc.rag import store
from irc.rag.chunking import chunk_markdown
from irc.rag.search import RunbookSearcher

pytestmark = pytest.mark.integration
TABLE = "test_chunks"
DIM = 16


class FakeEmbedder:
    """Bag-of-words hashed into 16 dims, normalised. Same words -> close vectors."""

    def embed(self, texts):
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in text.lower().split():
                out[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1
        return out / np.clip(np.linalg.norm(out, axis=1, keepdims=True), 1e-9, None)


DOCS = {
    "disk-full": "# Disk full\n\n## Symptoms\nNo space left on device, volume full\n",
    "cert": "# Certificate expired\n\n## Symptoms\nx509 certificate has expired tls handshake\n",
    "dns": "# DNS failure\n\n## Symptoms\nno such host lookup failed coredns\n",
}


@pytest.fixture(scope="module")
def conn():
    try:
        c = store.connect()
    except Exception as exc:  # noqa: BLE001 - any connection problem means "DB not up"
        pytest.skip(f"Postgres not reachable (run `make up`): {exc}")
    chunks = [ch for rid, md in DOCS.items() for ch in chunk_markdown(rid, md)]
    store.rebuild_table(c, chunks, FakeEmbedder().embed([ch.text for ch in chunks]), TABLE)
    yield c
    with c.cursor() as cur:
        cur.execute(f"DROP TABLE IF EXISTS {TABLE}")
    c.close()


def test_rows_and_hnsw_index_created(conn) -> None:
    assert len(store.all_chunks(conn, TABLE)) == 3
    with conn.cursor() as cur:
        cur.execute("SELECT indexdef FROM pg_indexes WHERE tablename = %s", (TABLE,))
        defs = " ".join(r[0] for r in cur.fetchall())
    assert "hnsw" in defs and "vector_cosine_ops" in defs


def test_vector_search_returns_nearest_first(conn) -> None:
    qvec = FakeEmbedder().embed(["x509 certificate has expired"])[0]
    results = store.vector_search(conn, qvec, 3, TABLE)
    dists = [d for _, d in results]
    assert dists == sorted(dists)
    top = {c.id: c for c in store.all_chunks(conn, TABLE)}[results[0][0]]
    assert top.runbook_id == "cert"


@pytest.mark.parametrize("mode", ["vector", "bm25", "hybrid"])
def test_searcher_modes_find_disk_full(conn, mode) -> None:
    s = RunbookSearcher(conn, FakeEmbedder(), table=TABLE)
    assert s.rank_runbooks("No space left on device", mode)[0] == "disk-full"


def test_search_returns_one_hit_per_runbook(conn) -> None:
    hits = RunbookSearcher(conn, FakeEmbedder(), table=TABLE).search("expired host space", k=3)
    assert len({h.runbook_id for h in hits}) == len(hits)
    assert [h.rank for h in hits] == list(range(1, len(hits) + 1))
