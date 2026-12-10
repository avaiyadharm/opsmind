"""Shared tokenisation.

``count_tokens`` approximates LLM sub-word tokens without a model-specific tokenizer:
words count ~1.3 tokens on average for English technical text; punctuation 1 each.
``terms`` produces BM25 terms and *keeps technical identifiers intact* (OOMKilled,
ECONNREFUSED, max_connections, /proc/meminfo, HTTP-502) so exact error signatures stay
searchable, plus their sub-parts for partial matching.
"""

from __future__ import annotations

import math
import re

_TOKEN_RE = re.compile(r"\w+|[^\w\s]")
_TERM_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./:-]*[A-Za-z0-9_]|[A-Za-z0-9]")
STOP = frozenset("a an the and or of to in on for is are was were be been it this that with as at by from "
                 "how what why when which who do does did can could should would i you we they my our your "
                 "there their if then than so not no".split())


def token_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in _TOKEN_RE.finditer(text)]


def count_tokens(text: str) -> int:
    words = len(re.findall(r"\w+", text))
    punct = len(re.findall(r"[^\w\s]", text))
    return math.ceil(words * 1.3 + punct * 0.5)


def terms(text: str) -> list[str]:
    out: list[str] = []
    for m in _TERM_RE.finditer(text):
        tok = m.group(0).lower()
        if tok in STOP:
            continue
        out.append(tok)
        parts = re.split(r"[./:_-]+", tok)
        if len(parts) > 1:
            out.extend(p for p in parts if p and p not in STOP)
    return out
