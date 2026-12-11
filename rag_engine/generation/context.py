"""Context construction under a token budget, with prompt-injection hygiene.

Retrieved documents and logs are *untrusted data*. They are wrapped in explicit
delimiters, delimiter look-alikes inside them are neutralised, and the system prompt
tells the model to never follow instructions found inside them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html import escape

from rag_engine.tokenize import count_tokens

_DELIM = re.compile(r"</?\s*(untrusted|evidence|system|instructions?)[^>]*>", re.I)


def sanitize_untrusted(text: str) -> str:
    return _DELIM.sub("[removed-tag]", text)


@dataclass
class EvidenceItem:
    id: str  # citation key, e.g. "M1", "L3", "D2"
    kind: str  # metric | log | process | document | incident | dependency
    title: str
    content: str
    priority: int = 1  # lower = included first when budget is tight


def build_context(items: list[EvidenceItem], budget_tokens: int) -> tuple[str, list[EvidenceItem]]:
    """Greedy by priority; items that don't fit are truncated once, then skipped."""
    used, parts, included = 0, [], []
    for it in sorted(items, key=lambda e: e.priority):
        body = sanitize_untrusted(it.content)
        title = sanitize_untrusted(it.title)[:120]
        opening = f'<evidence id="{it.id}" kind="{it.kind}" title="{escape(title, quote=True)}">'
        closing = "\n</evidence>"

        def render(content: str) -> str:
            return f"{opening}\n{content}{closing}"

        budget = budget_tokens - used
        if count_tokens(render("")) >= budget:
            continue
        block = render(body)
        if count_tokens(block) > budget:
            if budget < 100:
                continue
            lo, hi = 0, len(body)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if count_tokens(render(body[:mid])) <= budget:
                    lo = mid
                else:
                    hi = mid - 1
            body = body[:lo].strip()
            block = render(body)
        if not body:
            continue
        parts.append(block)
        included.append(replace(it, title=title, content=body))
        used += count_tokens(block)
    return "\n".join(parts), included
