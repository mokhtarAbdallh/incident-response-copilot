"""Runbook search: vector, BM25, hybrid (RRF), and hybrid + cross-encoder rerank.

All modes work at CHUNK level, then collapse to RUNBOOK level (a runbook's position = the
position of its best chunk), because the question we evaluate is "which runbook?".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

import psycopg
from rank_bm25 import BM25Okapi

from irc.rag import store
from irc.rag.embeddings import CrossEncoderReranker, Embedder
from irc.rag.fusion import dedupe_keep_order, reciprocal_rank_fusion

Mode = Literal["vector", "bm25", "hybrid", "hybrid_rerank"]
MODES: tuple[Mode, ...] = ("vector", "bm25", "hybrid", "hybrid_rerank")
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens. 'x509: OOMKilled 5xx' -> ['x509', 'oomkilled', '5xx']."""
    return _TOKEN.findall(text.lower())


@dataclass(frozen=True)
class Hit:
    runbook_id: str
    title: str
    section: str
    text: str
    rank: int


class RunbookSearcher:
    def __init__(
        self,
        conn: psycopg.Connection,
        embedder: Embedder,
        reranker: CrossEncoderReranker | None = None,
        table: str = store.DEFAULT_TABLE,
        candidates: int = 20,
    ) -> None:
        self.conn, self.embedder, self.reranker = conn, embedder, reranker
        self.table, self.candidates = table, candidates
        self.chunks = {c.id: c for c in store.all_chunks(conn, table)}
        self._ids = list(self.chunks)
        # BM25 lives in memory: fine for hundreds of chunks. At scale you'd use Postgres
        # full-text search, OpenSearch, or a BM25 extension instead.
        self._bm25 = BM25Okapi([tokenize(self.chunks[i].text) for i in self._ids])

    # ---- chunk-level rankings (lists of chunk ids, best first) ----
    def vector_chunks(self, query: str) -> list[int]:
        qvec = self.embedder.embed([query])[0]
        return [cid for cid, _ in store.vector_search(self.conn, qvec, self.candidates, self.table)]

    def bm25_chunks(self, query: str) -> list[int]:
        scores = self._bm25.get_scores(tokenize(query))
        order = sorted(range(len(self._ids)), key=lambda i: scores[i], reverse=True)
        return [self._ids[i] for i in order[: self.candidates] if scores[i] > 0]

    def hybrid_chunks(self, query: str) -> list[int]:
        return reciprocal_rank_fusion([self.vector_chunks(query), self.bm25_chunks(query)])

    def rerank_chunks(self, query: str, chunk_ids: list[int]) -> list[int]:
        if self.reranker is None:
            raise ValueError("hybrid_rerank needs a reranker")
        ids = chunk_ids[: self.candidates]
        scores = self.reranker.scores(query, [self.chunks[i].text for i in ids])
        return [i for _, i in sorted(zip(scores, ids, strict=True), key=lambda p: -p[0])]

    def chunk_ranking(self, query: str, mode: Mode) -> list[int]:
        if mode == "vector":
            return self.vector_chunks(query)
        if mode == "bm25":
            return self.bm25_chunks(query)
        hybrid = self.hybrid_chunks(query)
        return self.rerank_chunks(query, hybrid) if mode == "hybrid_rerank" else hybrid

    # ---- runbook level ----
    def rank_runbooks(self, query: str, mode: Mode) -> list[str]:
        return dedupe_keep_order(
            [self.chunks[i].runbook_id for i in self.chunk_ranking(query, mode)]
        )

    def search(self, query: str, mode: Mode = "hybrid", k: int = 3) -> list[Hit]:
        """Top-k runbooks, each with its best-matching chunk. This is what agents will call."""
        hits, seen = [], set()
        for cid in self.chunk_ranking(query, mode):
            c = self.chunks[cid]
            if c.runbook_id not in seen:
                seen.add(c.runbook_id)
                hits.append(Hit(c.runbook_id, c.title, c.section, c.text, len(hits) + 1))
            if len(hits) == k:
                break
        return hits
