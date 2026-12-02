from pathlib import Path

import pytest

from irc.rag.chunking import OVERVIEW, chunk_markdown, load_runbooks, split_sections

ROOT = Path(__file__).resolve().parents[2]

DOC = """# Disk full

Runbook ID: disk-full | Area: infra

## Symptoms
- No space left on device

## Mitigation
""" + " ".join(f"w{i}" for i in range(250))


def test_split_sections_finds_title_overview_and_sections() -> None:
    title, sections = split_sections(DOC)
    assert title == "Disk full"
    assert [s for s, _ in sections] == [OVERVIEW, "Symptoms", "Mitigation"]


def test_small_sections_stay_whole_and_get_header() -> None:
    chunks = chunk_markdown("disk-full", DOC, max_words=100, overlap=20)
    symptoms = [c for c in chunks if c.section == "Symptoms"]
    assert len(symptoms) == 1
    assert symptoms[0].text == "Disk full > Symptoms\n- No space left on device"


def test_long_section_is_windowed_with_overlap() -> None:
    chunks = [c for c in chunk_markdown("d", DOC, 100, 20) if c.section == "Mitigation"]
    bodies = [c.text.split("\n", 1)[1].split() for c in chunks]
    assert all(len(b) <= 100 for b in bodies)
    for a, b in zip(bodies, bodies[1:], strict=False):
        assert a[-20:] == b[:20]  # overlap carries over
    # nothing lost: every word appears in some chunk
    assert {w for b in bodies for w in b} == {f"w{i}" for i in range(250)}


def test_chunk_index_is_sequential() -> None:
    chunks = chunk_markdown("d", DOC, 100, 20)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_bad_overlap_rejected() -> None:
    with pytest.raises(ValueError):
        chunk_markdown("d", DOC, max_words=50, overlap=50)


def test_fixed_windows_ignore_headings_and_respect_size() -> None:
    from irc.rag.chunking import chunk_fixed

    chunks = chunk_fixed("d", DOC, max_words=100, overlap=20)
    assert all(c.section == "window" for c in chunks)
    bodies = [c.text.split("\n", 1)[1].split() for c in chunks]
    assert all(len(b) <= 100 for b in bodies)
    assert bodies[0][-20:] == bodies[1][:20]


def test_real_runbooks_load() -> None:
    chunks = load_runbooks(ROOT / "data" / "runbooks")
    ids = {c.runbook_id for c in chunks}
    assert len(ids) == 15
    assert all(c.title for c in chunks)
