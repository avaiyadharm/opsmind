"""Context construction under a token budget, with prompt-injection hygiene.

Retrieved documents and logs are *untrusted data*. They are wrapped in explicit
delimiters, delimiter look-alikes inside them are neutralised, and the system prompt
tells the model to never follow instructions found inside them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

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
        block = f'<evidence id="{it.id}" kind="{it.kind}" title="{sanitize_untrusted(it.title)[:120]}">\n{body}\n</evidence>'
        cost = count_tokens(block)
        if used + cost > budget_tokens:
            remaining = budget_tokens - used - 40
            if remaining < 60:
                continue
            ratio = remaining / cost
            body = body[: int(len(body) * ratio)] + " …[truncated]"
            block = f'<evidence id="{it.id}" kind="{it.kind}" title="{it.title[:120]}">\n{body}\n</evidence>'
            cost = count_tokens(block)
        parts.append(block)
        included.append(it)
        used += cost
    return "\n".join(parts), included
