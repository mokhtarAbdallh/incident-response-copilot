"""Phase 2 evaluation: runbook retrieval quality.

Reproduce:  make up && make eval     (or: uv run python eval/eval_rag.py)
Writes:     eval/rag_report.md

For each chunking config, chunks are embedded into their own pgvector table, then all
golden questions are run through 4 retrieval modes. Metrics are at RUNBOOK level:
hit@1, hit@3, hit@5, MRR, and mean latency per query.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from irc.rag import metrics as rm
from irc.rag import store
from irc.rag.chunking import load_runbooks
from irc.rag.embeddings import CrossEncoderReranker, SentenceTransformerEmbedder
from irc.rag.ingest import MAX_WORDS, OVERLAP, RUNBOOK_DIR
from irc.rag.search import MODES, RunbookSearcher

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "eval" / "rag_golden.jsonl"
REPORT = ROOT / "eval" / "rag_report.md"
# (strategy, max_words, overlap). 'section' = heading-aware (used in prod), 'fixed' = naive
CHUNK_CONFIGS = [
    ("section", 60, 15),
    ("section", MAX_WORDS, OVERLAP),
    ("fixed", 60, 15),
    ("fixed", MAX_WORDS, OVERLAP),
    ("fixed", 250, 50),
]
KS = (1, 3, 5)


def load_golden() -> list[dict]:
    return [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line]


def evaluate(searcher: RunbookSearcher, golden: list[dict], mode: str) -> dict:
    rankings, times = [], []
    for q in golden:
        t0 = time.perf_counter()
        rankings.append(searcher.rank_runbooks(q["question"], mode))
        times.append(time.perf_counter() - t0)
    expected = [q["expected"] for q in golden]
    try:
        mrr = rm.mrr(expected, rankings)
    except NotImplementedError:
        mrr = None
    by_type = {}
    for t in sorted({q["type"] for q in golden}):
        idx = [i for i, q in enumerate(golden) if q["type"] == t]
        by_type[t] = rm.mean_hit_at_k([expected[i] for i in idx], [rankings[i] for i in idx], 3)
    misses = [
        (q["id"], q["expected"], r[:3])
        for q, r in zip(golden, rankings, strict=True)
        if q["expected"] not in r[:3]
    ]
    return {
        **{f"hit@{k}": rm.mean_hit_at_k(expected, rankings, k) for k in KS},
        "mrr": mrr,
        "latency_ms": 1000 * float(np.mean(times)),
        "by_type_hit@3": by_type,
        "misses": misses,
    }


def fmt(v) -> str:
    if v is None:
        return "TODO"
    return f"{v:.3f}" if isinstance(v, float) else str(v)


def table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return "\n".join(out + ["| " + " | ".join(fmt(v) for v in r) + " |" for r in rows])


def main() -> int:
    golden = load_golden()
    embedder, reranker = SentenceTransformerEmbedder(), CrossEncoderReranker()
    results: dict[tuple[str, int, int], dict[str, dict]] = {}
    n_chunks: dict[tuple[str, int, int], int] = {}

    with store.connect() as conn:
        for cfg in CHUNK_CONFIGS:
            chunks = load_runbooks(RUNBOOK_DIR, cfg[1], cfg[2], strategy=cfg[0])
            n_chunks[cfg] = len(chunks)
            table_name = f"eval_chunks_{cfg[0]}_{cfg[1]}_{cfg[2]}"
            store.rebuild_table(conn, chunks, embedder.embed([c.text for c in chunks]), table_name)
            searcher = RunbookSearcher(conn, embedder, reranker, table=table_name)
            searcher.rank_runbooks("warm up", "hybrid_rerank")  # load models before timing
            results[cfg] = {mode: evaluate(searcher, golden, mode) for mode in MODES}
            print(
                f"chunks {cfg}: "
                + "  ".join(f"{m} hit@3={results[cfg][m]['hit@3']:.3f}" for m in MODES)
            )

    main_cfg = ("section", MAX_WORDS, OVERLAP)
    main = results[main_cfg]
    types = sorted({q["type"] for q in golden})
    n_types = {t: sum(q["type"] == t for q in golden) for t in types}

    md = f"""# Runbook retrieval report (Phase 2)

_Generated {
        datetime.now(
            UTC
        ):%Y-%m-%d %H:%M} UTC by `eval/eval_rag.py`. Reproduce: `make up && make eval`._

## Setup
- Corpus: {len(list(RUNBOOK_DIR.glob("*.md")))} runbooks in `data/runbooks/`.
- Golden set: {len(golden)} questions (`eval/rag_golden.jsonl`), one expected runbook each.
  Types: {", ".join(f"{t} {n_types[t]}" for t in types)}.
- Embeddings: `{embedder.model_name}` (local). Reranker: `{reranker.model_name}`.
- Vector search: pgvector, cosine distance, HNSW index. BM25: rank-bm25 (Okapi) in memory.
- Hybrid: Reciprocal Rank Fusion (k=60) of top-20 vector + top-20 BM25 chunks.
  Rerank: cross-encoder re-scores the top-20 fused chunks.
- Metrics at runbook level (a runbook's rank = rank of its best chunk).

## Main config: section-aware chunks, max {main_cfg[1]} words, overlap {main_cfg[2]} ({
        n_chunks[main_cfg]
    } chunks)
{
        table(
            ["mode", "hit@1", "hit@3", "hit@5", "MRR", "ms/query"],
            [
                [
                    m,
                    main[m]["hit@1"],
                    main[m]["hit@3"],
                    main[m]["hit@5"],
                    main[m]["mrr"],
                    main[m]["latency_ms"],
                ]
                for m in MODES
            ],
        )
    }

## hit@3 by question type (main config)
{table(["mode"] + types, [[m] + [main[m]["by_type_hit@3"][t] for t in types] for m in MODES])}

## Chunking sweep (hit@3 / hit@1)
Note: no runbook section is longer than ~80 words, so section-aware chunking at 120+ words
never windows anything. The `fixed` rows ignore headings and are the real chunk-size test.
(Added after the first run showed the section-only sweep was flat; see Iteration history.)

{
        table(
            ["strategy", "max words / overlap", "chunks"] + [f"{m} @3 / @1" for m in MODES],
            [
                [c[0], f"{c[1]} / {c[2]}", n_chunks[c]]
                + [f"{results[c][m]['hit@3']:.3f} / {results[c][m]['hit@1']:.3f}" for m in MODES]
                for c in CHUNK_CONFIGS
            ],
        )
    }

## Misses in top 3 (main config)
{
        table(
            ["mode", "question", "expected", "got top 3"],
            [[m, qid, exp, ", ".join(got)] for m in MODES for qid, exp, got in main[m]["misses"]],
        )
        if any(main[m]["misses"] for m in MODES)
        else "None."
    }

## Iteration history
- First run compared section-aware chunking at 60/120/250 words only: results were
  identical because sections are short. Added the naive `fixed` strategy so the sweep
  actually measures chunk size. Golden set and retrieval code unchanged.

## Caveats
- q30 ("spike on latency and error_rate right after deploy") was flagged as borderline
  before the first run: http-5xx-spike is also a defensible answer. Kept as committed.
- Small, self-written corpus and golden set (same author), so expect optimistic numbers.
  The golden set was committed before any retrieval code existed (see git history) to avoid
  tuning questions to results, but vocabulary overlap between author and questions remains.
- With {len(golden)} questions, one question = {100 / len(golden):.1f} percentage points.
  Differences of 1-2 questions are noise.
- Latency is measured on a laptop CPU, including the embedding/reranker forward pass.
"""
    REPORT.write_text(md, encoding="utf-8")
    m = main
    print(
        f"main config {main_cfg}: "
        + " | ".join(
            f"{mode}: hit@1 {m[mode]['hit@1']:.3f} hit@3 {m[mode]['hit@3']:.3f} "
            f"MRR {fmt(m[mode]['mrr'])} {m[mode]['latency_ms']:.0f}ms"
            for mode in MODES
        )
    )
    print(f"wrote {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
