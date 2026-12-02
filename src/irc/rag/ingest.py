"""Index the runbooks into pgvector.   Usage:  make ingest   (needs `make up` first)"""

from __future__ import annotations

import time
from pathlib import Path

from irc.rag import store
from irc.rag.chunking import load_runbooks
from irc.rag.embeddings import SentenceTransformerEmbedder

RUNBOOK_DIR = Path(__file__).resolve().parents[3] / "data" / "runbooks"
MAX_WORDS, OVERLAP = 120, 30  # chosen from the chunk-size sweep in eval/rag_report.md


def main() -> None:
    t0 = time.perf_counter()
    chunks = load_runbooks(RUNBOOK_DIR, MAX_WORDS, OVERLAP)
    vectors = SentenceTransformerEmbedder().embed([c.text for c in chunks])
    with store.connect() as conn:
        store.rebuild_table(conn, chunks, vectors)
    n_runbooks = len({c.runbook_id for c in chunks})
    print(
        f"indexed {len(chunks)} chunks from {n_runbooks} runbooks into "
        f"'{store.DEFAULT_TABLE}' (dim {vectors.shape[1]}) in {time.perf_counter() - t0:.1f}s"
    )


if __name__ == "__main__":
    main()
