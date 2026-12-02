"""Markdown-aware chunking for runbooks.

Strategy:
1. Split on `## ` headings: a chunk never mixes two sections ("Symptoms" + "Escalation").
2. A section longer than `max_words` is cut into word windows of `max_words`, each window
   starting `max_words - overlap` words after the previous one. The overlap means a sentence
   cut at a boundary still appears whole in at least one chunk.
3. Every chunk starts with a header "<Runbook title> > <Section>". A chunk that only says
   "Raise the limit by 25%" is useless alone; with "Pod OOMKilled > Mitigation" in front,
   both BM25 and the embedding know what it is about.

Trade-off: small chunks = precise matches but little context; big chunks = context but the
embedding averages many topics and gets "blurry". We measure several sizes in the eval.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

OVERVIEW = "Overview"


@dataclass(frozen=True)
class Chunk:
    runbook_id: str
    title: str
    section: str
    chunk_index: int  # position within the runbook, 0-based
    text: str  # header + body: what gets embedded and BM25-indexed


def split_sections(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """Return (title, [(section_name, body), ...]). Text before the first `##` is "Overview"."""
    title, current, sections = "", OVERVIEW, []
    body: list[str] = []
    for line in markdown.splitlines():
        if line.startswith("# ") and not title:
            title = line[2:].strip()
        elif line.startswith("## "):
            if "".join(body).strip():
                sections.append((current, "\n".join(body).strip()))
            current, body = line[3:].strip(), []
        else:
            body.append(line)
    if "".join(body).strip():
        sections.append((current, "\n".join(body).strip()))
    return title, sections


def _windows(words: list[str], max_words: int, overlap: int) -> list[list[str]]:
    step = max_words - overlap
    out = []
    for start in range(0, len(words), step):
        out.append(words[start : start + max_words])
        if start + max_words >= len(words):
            break
    return out


def chunk_markdown(
    runbook_id: str, markdown: str, max_words: int = 120, overlap: int = 30
) -> list[Chunk]:
    if not 0 <= overlap < max_words:
        raise ValueError("need 0 <= overlap < max_words")
    title, sections = split_sections(markdown)
    chunks: list[Chunk] = []
    for section, body in sections:
        words = body.split()
        pieces = (
            [body]
            if len(words) <= max_words
            else [" ".join(w) for w in _windows(words, max_words, overlap)]
        )
        for piece in pieces:
            text = f"{title} > {section}\n{piece}"
            chunks.append(Chunk(runbook_id, title, section, len(chunks), text))
    return chunks


def chunk_fixed(
    runbook_id: str, markdown: str, max_words: int = 120, overlap: int = 30
) -> list[Chunk]:
    """Baseline: ignore headings, slide fixed word windows over the whole document.

    This is what many tutorials do. Windows can straddle two sections ("...Escalation /
    Symptoms..."), which is exactly the failure section-aware chunking avoids. Only the
    runbook title is kept as a header, so the comparison isolates the effect of headings.
    """
    if not 0 <= overlap < max_words:
        raise ValueError("need 0 <= overlap < max_words")
    title, sections = split_sections(markdown)
    words = " ".join(f"{name}: {body}" for name, body in sections).split()
    return [
        Chunk(runbook_id, title, "window", i, f"{title}\n{' '.join(w)}")
        for i, w in enumerate(_windows(words, max_words, overlap))
    ]


STRATEGIES = {"section": chunk_markdown, "fixed": chunk_fixed}


def load_runbooks(
    folder: str | Path, max_words: int = 120, overlap: int = 30, strategy: str = "section"
) -> list[Chunk]:
    """Chunk every *.md file in `folder`. The runbook id is the file name without .md."""
    chunker = STRATEGIES[strategy]
    chunks: list[Chunk] = []
    for path in sorted(Path(folder).glob("*.md")):
        md = path.read_text(encoding="utf-8")
        chunks.extend(chunker(path.stem, md, max_words, overlap))
    return chunks
