"""runbooks-mcp: exposes the Phase 2 RAG search over runbooks as MCP tools + a resource.

Run (stdio):     uv run python -m irc.mcp_servers.runbooks     (needs `make up && make ingest`)
Inspect:         make inspect-runbooks

Tool vs resource, both shown here:
- Tools (`search_runbooks`, `get_runbook`) are called by the MODEL when it decides to.
- The resource `runbook://{runbook_id}` is read by the CLIENT/app (e.g. a user attaching
  a runbook as context). Same data, different control: who decides to fetch it.
Many clients (and most agent frameworks) only use tools, so get_runbook exists as a tool too.
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from irc.rag.chunking import split_sections
from irc.rag.ingest import RUNBOOK_DIR
from irc.rag.search import Mode, RunbookSearcher

log = logging.getLogger(__name__)
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)
RUNBOOK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class RunbookHit(BaseModel):
    rank: int
    runbook_id: str
    title: str
    section: str = Field(description="Section of the best-matching chunk")
    snippet: str


class SearchResult(BaseModel):
    query: str
    mode: str
    hits: list[RunbookHit]


class Runbook(BaseModel):
    runbook_id: str
    title: str
    markdown: str


class _Lazy:
    """Build the searcher once, thread-safely. Failures are not cached: the next call retries
    (e.g. Postgres was still starting)."""

    def __init__(self, factory: Callable[[], RunbookSearcher]) -> None:
        self._factory, self._value, self._lock = factory, None, threading.Lock()

    def __call__(self) -> RunbookSearcher:
        with self._lock:  # a search arriving during warm-up waits here, in a worker thread
            if self._value is None:
                self._value = self._factory()
            return self._value


def build_server(
    searcher_factory: Callable[[], RunbookSearcher],
    runbook_dir: Path = RUNBOOK_DIR,
    warm_up: bool = False,
) -> MCPServer:
    """Loading the embedding model + connecting to Postgres is slow (minutes on a cold
    Windows machine). It must not block `initialize`, or the client thinks the server is
    dead. So: lazy, and with `warm_up=True` already started in a background thread.
    (Sync tools run in a worker thread, `anyio.to_thread.run_sync` in mcp/server/mcpserver/
    resolve.py, so waiting on the lock does not freeze the event loop.)"""
    mcp = MCPServer(
        "runbooks-mcp",
        instructions="Search and read the team's incident runbooks. Read-only.",
    )
    searcher = _Lazy(searcher_factory)
    if warm_up:
        threading.Thread(target=_warm, args=(searcher,), daemon=True, name="warm-up").start()

    def load(runbook_id: str) -> Runbook:
        # Validate BEFORE touching the filesystem: the id comes from an LLM, and an LLM
        # can be prompt-injected into asking for "../../.env". Allow-list, don't block-list.
        path = runbook_dir / f"{runbook_id}.md"
        if not RUNBOOK_ID.fullmatch(runbook_id) or not path.is_file():
            known = ", ".join(sorted(p.stem for p in runbook_dir.glob("*.md")))
            raise ToolError(f"unknown runbook_id {runbook_id!r}. Known ids: {known}")
        md = path.read_text(encoding="utf-8")
        return Runbook(runbook_id=runbook_id, title=split_sections(md)[0], markdown=md)

    @mcp.tool(annotations=READ_ONLY)
    def search_runbooks(
        query: Annotated[str, Field(min_length=3, max_length=500)],
        k: Annotated[int, Field(ge=1, le=5)] = 3,
        mode: Mode = "hybrid",
    ) -> SearchResult:
        """Find the runbooks most relevant to an alert or symptom description (e.g. an error
        message, "pods restarting with exit code 137"). Returns the top-k runbooks, each with
        its best-matching section. Then call get_runbook for the full procedure.
        mode: "hybrid" (default, BM25 + vector), "hybrid_rerank" (more precise, ~20x slower),
        "vector" or "bm25"."""
        try:
            hits = searcher().search(query, mode=mode, k=k)
        except Exception as exc:  # DB down, model missing, ...: tell the model, don't crash
            log.exception("search failed")
            raise ToolError(f"runbook search unavailable: {type(exc).__name__}") from exc
        return SearchResult(
            query=query,
            mode=mode,
            hits=[
                RunbookHit(
                    rank=h.rank,
                    runbook_id=h.runbook_id,
                    title=h.title,
                    section=h.section,
                    snippet=h.text,
                )
                for h in hits
            ],
        )

    @mcp.tool(annotations=READ_ONLY)
    def get_runbook(runbook_id: str) -> Runbook:
        """Full markdown of one runbook (symptoms, diagnosis, mitigation, remediation
        proposal with risk and rollback). `runbook_id` comes from search_runbooks."""
        return load(runbook_id)

    @mcp.resource("runbook://{runbook_id}", mime_type="text/markdown")
    def runbook_resource(runbook_id: str) -> str:
        """A runbook as a readable resource, for clients that attach context themselves."""
        return load(runbook_id).markdown

    return mcp


def _warm(searcher: _Lazy) -> None:
    try:
        searcher()
        log.info("runbooks-mcp: search backend warm")
    except Exception:  # noqa: BLE001 - logged; the first real search will retry
        log.exception("warm-up failed")


def default_searcher() -> RunbookSearcher:
    from irc.rag import store
    from irc.rag.embeddings import SentenceTransformerEmbedder

    s = RunbookSearcher(store.connect(), SentenceTransformerEmbedder())
    s.embedder.embed(["warm up"])  # the model itself is lazy: force the load now
    return s


def main() -> None:
    logging.basicConfig(level=logging.INFO)  # stderr; stdout belongs to the protocol
    build_server(default_searcher, warm_up=True).run(transport="stdio")
