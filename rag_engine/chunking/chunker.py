"""Heading-aware, token-budgeted chunking with overlap.

1. Split markdown into sections at headings (#..######), remembering the heading path.
2. Merge tiny adjacent sections (< min_tokens) so we don't index fragments.
3. Within a section, slide a window of ``chunk_tokens`` with ``overlap`` tokens,
   snapping the window end back to a paragraph/sentence/line boundary when one exists
   in the last 25% of the window (avoids cutting mid-sentence / mid-code-block line).
Defaults: 500 tokens, 75 overlap (approximate tokens; see rag_engine.tokenize).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rag_engine.tokenize import count_tokens, token_spans

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$", re.M)


@dataclass
class Chunk:
    ordinal: int
    text: str
    heading: str
    page: int | None
    token_count: int


def split_sections(text: str) -> list[tuple[str, str]]:
    matches = list(_HEADING.finditer(text))
    if not matches:
        return [("", text)]
    sections: list[tuple[str, str]] = []
    if matches[0].start() > 0 and text[: matches[0].start()].strip():
        sections.append(("", text[: matches[0].start()]))
    path: list[tuple[int, str]] = []
    for i, m in enumerate(matches):
        level, title = len(m.group(1)), m.group(2).strip()
        path = [(lv, t) for lv, t in path if lv < level] + [(level, title)]
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.start():end]
        sections.append((" > ".join(t for _, t in path), body))
    return sections


def _boundary_end(text: str, spans: list[tuple[int, int]], i: int, j: int) -> int:
    """Return a token index <= j at a natural boundary, searching the last 25%."""
    lo = i + max(1, (j - i) * 3 // 4)
    best = None
    for k in range(j - 1, lo - 1, -1):
        gap = text[spans[k][1]: spans[k + 1][0]] if k + 1 < len(spans) else "\n\n"
        if "\n\n" in gap:
            return k + 1
        if best is None and (text[spans[k][0]:spans[k][1]] in ".!?" or "\n" in gap):
            best = k + 1
    return best or j


def chunk_text(text: str, chunk_tokens: int = 500, overlap: int = 75, min_tokens: int = 40,
               page: int | None = None, start_ordinal: int = 0) -> list[Chunk]:
    if overlap >= chunk_tokens:
        raise ValueError("overlap must be smaller than chunk size")
    # our span tokens are ~words+punct; convert the budget from approx-LLM tokens
    span_budget = max(20, int(chunk_tokens / 1.15))
    span_overlap = int(overlap / 1.15)
    merged: list[tuple[str, str]] = []
    for heading, body in split_sections(text):
        if merged and count_tokens(merged[-1][1]) < min_tokens:
            merged[-1] = (merged[-1][0] or heading, merged[-1][1] + "\n\n" + body)
        else:
            merged.append((heading, body))
    chunks: list[Chunk] = []
    for heading, body in merged:
        body = body.strip()
        if not body:
            continue
        spans = token_spans(body)
        i = 0
        while i < len(spans):
            j = min(i + span_budget, len(spans))
            if j < len(spans):
                j = _boundary_end(body, spans, i, j)
            piece = body[spans[i][0]: spans[j - 1][1]].strip()
            chunks.append(Chunk(start_ordinal + len(chunks), piece, heading, page, count_tokens(piece)))
            if j >= len(spans):
                break
            i = max(j - span_overlap, i + 1)
    return chunks


def chunk_pages(pages: list[tuple[int | None, str]], chunk_tokens: int = 500, overlap: int = 75) -> list[Chunk]:
    out: list[Chunk] = []
    for page, text in pages:
        out.extend(chunk_text(text, chunk_tokens, overlap, page=page, start_ordinal=len(out)))
    return out
