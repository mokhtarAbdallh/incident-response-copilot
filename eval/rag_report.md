# Runbook retrieval report (Phase 2)

_Generated 2026-12-02 13:08 UTC by `eval/eval_rag.py`. Reproduce: `make up && make eval`._

## Setup
- Corpus: 15 runbooks in `data/runbooks/`.
- Golden set: 30 questions (`eval/rag_golden.jsonl`), one expected runbook each.
  Types: alert 8, lexical 7, paraphrase 15.
- Embeddings: `sentence-transformers/all-MiniLM-L6-v2` (local). Reranker: `cross-encoder/ms-marco-MiniLM-L6-v2`.
- Vector search: pgvector, cosine distance, HNSW index. BM25: rank-bm25 (Okapi) in memory.
- Hybrid: Reciprocal Rank Fusion (k=60) of top-20 vector + top-20 BM25 chunks.
  Rerank: cross-encoder re-scores the top-20 fused chunks.
- Metrics at runbook level (a runbook's rank = rank of its best chunk).

## Main config: section-aware chunks, max 120 words, overlap 30 (105 chunks)
| mode | hit@1 | hit@3 | hit@5 | MRR | ms/query |
|---|---|---|---|---|---|
| vector | 0.900 | 0.967 | 1.000 | TODO | 31.185 |
| bm25 | 0.867 | 0.867 | 0.900 | TODO | 1.512 |
| hybrid | 0.900 | 0.967 | 0.967 | TODO | 28.988 |
| hybrid_rerank | 0.933 | 0.967 | 0.967 | TODO | 674.328 |

## hit@3 by question type (main config)
| mode | alert | lexical | paraphrase |
|---|---|---|---|
| vector | 0.875 | 1.000 | 1.000 |
| bm25 | 0.875 | 1.000 | 0.800 |
| hybrid | 0.875 | 1.000 | 1.000 |
| hybrid_rerank | 0.875 | 1.000 | 1.000 |

## Chunking sweep (hit@3 / hit@1)
Note: no runbook section is longer than ~80 words, so section-aware chunking at 120+ words
never windows anything. The `fixed` rows ignore headings and are the real chunk-size test.
(Added after the first run showed the section-only sweep was flat; see Iteration history.)

| strategy | max words / overlap | chunks | vector @3 / @1 | bm25 @3 / @1 | hybrid @3 / @1 | hybrid_rerank @3 / @1 |
|---|---|---|---|---|---|---|
| section | 60 / 15 | 110 | 0.967 / 0.900 | 0.867 / 0.867 | 0.967 / 0.900 | 0.967 / 0.933 |
| section | 120 / 30 | 105 | 0.967 / 0.900 | 0.867 / 0.867 | 0.967 / 0.900 | 0.967 / 0.933 |
| fixed | 60 / 15 | 87 | 0.933 / 0.800 | 0.867 / 0.867 | 0.967 / 0.867 | 0.967 / 0.900 |
| fixed | 120 / 30 | 45 | 0.933 / 0.867 | 0.900 / 0.867 | 0.967 / 0.933 | 0.967 / 0.933 |
| fixed | 250 / 50 | 24 | 0.967 / 0.767 | 0.933 / 0.833 | 0.933 / 0.900 | 0.967 / 0.933 |

## Misses in top 3 (main config)
| mode | question | expected | got top 3 |
|---|---|---|---|
| vector | q30 | bad-deploy-rollback | high-latency, http-5xx-spike, high-cpu |
| bm25 | q02 | oomkilled-pod | metrics-flatline, crashloopbackoff, http-5xx-spike |
| bm25 | q12 | high-cpu | db-connection-exhaustion, high-latency, disk-full |
| bm25 | q29 | high-latency | redis-cache-eviction, high-cpu, bad-deploy-rollback |
| bm25 | q30 | bad-deploy-rollback | high-latency, http-5xx-spike, memory-leak |
| hybrid | q30 | bad-deploy-rollback | high-latency, http-5xx-spike, memory-leak |
| hybrid_rerank | q30 | bad-deploy-rollback | http-5xx-spike, high-latency, memory-leak |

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
- With 30 questions, one question = 3.3 percentage points.
  Differences of 1-2 questions are noise.
- Latency is measured on a laptop CPU, including the embedding/reranker forward pass.
