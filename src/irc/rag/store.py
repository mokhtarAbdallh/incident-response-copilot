"""pgvector storage for runbook chunks.

HNSW index (Hierarchical Navigable Small World): a layered graph where each vector links to
its near neighbours. Search starts at the sparse top layer, greedily walks toward the query,
then drops to denser layers. Approximate (may miss the true nearest neighbour) but
~log(n) instead of comparing with every row. `vector_cosine_ops` = index for `<=>`.
With 15 runbooks the planner may just scan the table; the index matters at 100k+ chunks.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg import sql

from irc.common.config import get_settings
from irc.rag.chunking import Chunk

DEFAULT_TABLE = "runbook_chunks"


@dataclass(frozen=True)
class StoredChunk:
    id: int
    runbook_id: str
    title: str
    section: str
    text: str


def connect(url: str | None = None) -> psycopg.Connection:
    conn = psycopg.connect(url or get_settings().database_url, autocommit=True)
    register_vector(conn)  # teaches psycopg to send/receive numpy arrays as `vector`
    return conn


def rebuild_table(
    conn: psycopg.Connection,
    chunks: Sequence[Chunk],
    vectors: np.ndarray,
    table: str = DEFAULT_TABLE,
) -> None:
    """Drop and recreate `table` with these chunks. Idempotent: same input -> same table."""
    if len(chunks) != len(vectors):
        raise ValueError("one vector per chunk")
    t = sql.Identifier(table)
    dim = int(vectors.shape[1])
    with conn.cursor() as cur:
        cur.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(t))
        cur.execute(
            sql.SQL(
                """CREATE TABLE {} (
                    id          bigserial PRIMARY KEY,
                    runbook_id  text NOT NULL,
                    title       text NOT NULL,
                    section     text NOT NULL,
                    chunk_index int  NOT NULL,
                    text        text NOT NULL,
                    embedding   vector({}) NOT NULL
                )"""
            ).format(t, sql.Literal(dim))
        )
        cur.executemany(
            sql.SQL(
                "INSERT INTO {} (runbook_id, title, section, chunk_index, text, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s)"
            ).format(t),
            [
                (c.runbook_id, c.title, c.section, c.chunk_index, c.text, v)
                for c, v in zip(chunks, vectors, strict=True)
            ],
        )
        # build the index AFTER bulk insert: faster than updating it row by row
        cur.execute(
            sql.SQL("CREATE INDEX ON {} USING hnsw (embedding vector_cosine_ops)").format(t)
        )


def all_chunks(conn: psycopg.Connection, table: str = DEFAULT_TABLE) -> list[StoredChunk]:
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("SELECT id, runbook_id, title, section, text FROM {} ORDER BY id").format(
                sql.Identifier(table)
            )
        )
        return [StoredChunk(*row) for row in cur.fetchall()]


def vector_search(
    conn: psycopg.Connection, query_vec: np.ndarray, limit: int, table: str = DEFAULT_TABLE
) -> list[tuple[int, float]]:
    """Return [(chunk_id, cosine_distance)] nearest first. Distance = 1 - cosine similarity."""
    q = np.asarray(query_vec, dtype=np.float32)
    with conn.cursor() as cur:
        # ORDER BY must be the `<=>` expression itself (not an alias) for HNSW to be usable
        cur.execute(
            sql.SQL(
                "SELECT id, embedding <=> %s FROM {} ORDER BY embedding <=> %s LIMIT %s"
            ).format(sql.Identifier(table)),
            (q, q, limit),
        )
        return [(int(i), float(d)) for i, d in cur.fetchall()]
