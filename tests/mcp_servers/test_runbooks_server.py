"""runbooks-mcp over a real in-process MCP session.

Unit part needs no database (get_runbook reads files; the searcher is lazy).
Integration part indexes the real 15 runbooks with a fake embedder into pgvector.
"""

import pytest
from mcp import Client

from irc.mcp_servers.runbooks.server import build_server
from irc.rag import store
from irc.rag.chunking import load_runbooks
from irc.rag.ingest import RUNBOOK_DIR
from irc.rag.search import RunbookSearcher

pytestmark = pytest.mark.anyio
TABLE = "test_mcp_chunks"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _no_search():
    raise ConnectionError("db down")


@pytest.fixture
async def offline_client():
    """Server whose search backend is broken: file-based tools must still work."""
    async with Client(build_server(_no_search), raise_exceptions=True) as c:
        yield c


async def test_tools_and_resource_template_are_advertised(offline_client) -> None:
    tools = {t.name: t for t in (await offline_client.list_tools()).tools}
    assert set(tools) == {"search_runbooks", "get_runbook"}
    schema = tools["search_runbooks"].input_schema["properties"]
    assert schema["k"]["maximum"] == 5
    assert set(schema["mode"]["enum"]) == {"vector", "bm25", "hybrid", "hybrid_rerank"}
    templates = (await offline_client.list_resource_templates()).resource_templates
    assert [t.uri_template for t in templates] == ["runbook://{runbook_id}"]


async def test_get_runbook_returns_full_markdown(offline_client) -> None:
    res = await offline_client.call_tool("get_runbook", {"runbook_id": "disk-full"})
    assert not res.is_error
    assert res.structured_content["title"]
    assert "## Mitigation" in res.structured_content["markdown"]


@pytest.mark.parametrize("bad_id", ["../../.env", "DISK-FULL", "nope", "disk-full/../x"])
async def test_get_runbook_rejects_unknown_or_unsafe_ids(offline_client, bad_id) -> None:
    res = await offline_client.call_tool("get_runbook", {"runbook_id": bad_id})
    assert res.is_error
    assert "disk-full" in res.content[0].text  # error lists valid ids so the LLM can retry


async def test_resource_read(offline_client) -> None:
    res = await offline_client.read_resource("runbook://oomkilled-pod")
    assert "OOM" in res.contents[0].text


async def test_search_backend_down_is_a_tool_error(offline_client) -> None:
    res = await offline_client.call_tool("search_runbooks", {"query": "disk is full"})
    assert res.is_error
    assert "unavailable" in res.content[0].text


async def test_search_validates_input(offline_client) -> None:
    res = await offline_client.call_tool("search_runbooks", {"query": "disk", "k": 50})
    assert res.is_error


@pytest.fixture(scope="module")
def indexed(fake_embedder):
    try:
        conn = store.connect()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres not reachable (run `make up`): {exc}")
    chunks = load_runbooks(RUNBOOK_DIR)
    store.rebuild_table(conn, chunks, fake_embedder.embed([c.text for c in chunks]), TABLE)
    yield conn, fake_embedder
    with conn.cursor() as cur:
        cur.execute(f"DROP TABLE IF EXISTS {TABLE}")
    conn.close()


@pytest.mark.integration
async def test_search_over_real_runbooks(indexed) -> None:
    conn, emb = indexed
    server = build_server(lambda: RunbookSearcher(conn, emb, table=TABLE))
    async with Client(server, raise_exceptions=True) as client:
        res = await client.call_tool(
            "search_runbooks", {"query": "No space left on device", "k": 3, "mode": "bm25"}
        )
    hits = res.structured_content["hits"]
    assert [h["rank"] for h in hits] == [1, 2, 3]
    assert hits[0]["runbook_id"] == "disk-full"
    assert len({h["runbook_id"] for h in hits}) == 3


async def test_warm_up_builds_searcher_once_and_search_waits_for_it() -> None:
    import threading
    import time

    from irc.rag.search import Hit

    calls, ready = [], threading.Event()

    class SlowSearcher:
        def search(self, query, mode, k):
            return [Hit("disk-full", "Disk full", "Symptoms", "text", 1)]

    def factory():
        calls.append(1)
        time.sleep(0.3)  # simulate the slow model load
        ready.set()
        return SlowSearcher()

    async with Client(build_server(factory, warm_up=True), raise_exceptions=True) as c:
        res = await c.call_tool("search_runbooks", {"query": "disk is full"})
    assert ready.is_set()
    assert res.structured_content["hits"][0]["runbook_id"] == "disk-full"
    assert len(calls) == 1  # warm-up thread and the tool call shared one build
