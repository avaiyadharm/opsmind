"""Tail explicitly configured log files (never discovers files on its own).

Keeps a byte offset per file; on truncation/rotation (size < offset) it restarts
from 0. Reads at most ``MAX_BYTES_PER_TICK`` per file per interval to bound cost.
Secrets are redacted on the agent *before* leaving the host.
"""

from __future__ import annotations

import os
import re
from typing import Any

from agent.collectors.base import Collector, register

MAX_BYTES_PER_TICK = 64 * 1024
MAX_LINE = 2000

_REDACT = [
    (re.compile(r"(?i)(authorization:\s*)(bearer|basic)\s+[^\s\"']+"), r"\1\2 [REDACTED]"),
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)(\s*[=:]\s*)[^\s,;\"']+"), r"\1\2[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
]


def redact(line: str) -> str:
    for pat, repl in _REDACT:
        line = pat.sub(repl, line)
    return line


@register
class LogCollector(Collector):
    name = "logs"

    def __init__(self, config) -> None:
        super().__init__(config)
        self._offsets: dict[str, int] = {}
        for path in config.log_files:  # start at EOF: ship only new lines
            try:
                self._offsets[path] = os.path.getsize(path)
            except OSError:
                self._offsets[path] = 0

    def collect(self) -> dict[str, Any]:
        lines: list[dict[str, str]] = []
        for path in self.config.log_files:
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            off = self._offsets.get(path, 0)
            if size < off:  # rotated or truncated
                off = 0
            if size == off:
                continue
            with open(path, "rb") as fh:
                fh.seek(off)
                chunk = fh.read(MAX_BYTES_PER_TICK)
            # only consume complete lines
            last_nl = chunk.rfind(b"\n")
            if last_nl < 0:
                continue
            chunk = chunk[: last_nl + 1]
            self._offsets[path] = off + len(chunk)
            for raw in chunk.decode("utf-8", "replace").splitlines():
                if raw.strip():
                    lines.append({"source": path, "line": redact(raw[:MAX_LINE])})
        return {"lines": lines}
