"""Log parsing, normalisation, redaction and error-signature extraction.

Signature algorithm (O(L) per line):
1. redact secrets
2. normalise variable tokens -> placeholders (UUIDs, IPs, hex, numbers, paths, quoted strings)
3. signature = first 16 hex chars of sha1(severity + normalised template)
Lines that differ only by variable parts (pids, ids, timings) share a signature, which
enables duplicate collapse and recurring-error detection.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime

SEVERITIES = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_SEV_ALIASES = {"WARN": "WARNING", "ERR": "ERROR", "FATAL": "CRITICAL", "CRIT": "CRITICAL", "EMERG": "CRITICAL",
                "ALERT": "CRITICAL", "NOTICE": "INFO", "TRACE": "DEBUG", "PANIC": "CRITICAL", "SEVERE": "ERROR"}
_SEV_RE = re.compile(r"\b(DEBUG|INFO|NOTICE|WARN(?:ING)?|ERR(?:OR)?|CRIT(?:ICAL)?|FATAL|EMERG|ALERT|TRACE|PANIC|SEVERE)\b", re.I)
_TS_PATTERNS = [
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"), None),
]
_REDACTIONS = [
    (re.compile(r"(?i)(authorization\"?\s*[:=]\s*\"?)(bearer|basic|token)\s+[^\s\"',]+"), r"\1\2 [REDACTED]"),
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|client[_-]?secret)(\"?\s*[=:]\s*\"?)[^\s,;\"'}]+"), r"\1\2[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_KEY]"),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^:/\s]+:)([^@\s]+)(@)"), r"\1[REDACTED]\3"),  # creds in URLs
]
_NORMALISERS = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<uuid>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"), "<ts>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<ip>"),
    (re.compile(r"\b0x[0-9a-f]+\b|\b[0-9a-f]{12,}\b", re.I), "<hex>"),
    (re.compile(r"(?:/[\w.-]+){2,}"), "<path>"),
    (re.compile(r"\"[^\"]*\"|'[^']*'"), "<str>"),
    (re.compile(r"\b\d+(?:\.\d+)?(?:ms|s|kb|mb|gb|%)?\b", re.I), "<num>"),
    (re.compile(r"\s+"), " "),
]
MAX_MESSAGE = 4000


def redact(text: str) -> str:
    for pat, repl in _REDACTIONS:
        text = pat.sub(repl, text)
    return text


def normalise(message: str) -> str:
    out = message
    for pat, repl in _NORMALISERS:
        out = pat.sub(repl, out)
    return out.strip().lower()


def signature(severity: str, message: str) -> str:
    return hashlib.sha1(f"{severity}|{normalise(message)}".encode(), usedforsecurity=False).hexdigest()[:16]


def normalise_severity(raw: str | None) -> str:
    if not raw:
        return "INFO"
    s = raw.strip().upper()
    s = _SEV_ALIASES.get(s, s)
    return s if s in SEVERITIES else "INFO"


@dataclass
class ParsedLog:
    timestamp: datetime
    severity: str
    message: str
    signature: str
    template: str
    structured: dict


def parse_line(line: str, source: str = "", default_ts: datetime | None = None) -> ParsedLog:
    """Parse JSON (structured) or plain-text log lines."""
    line = line.strip()[:MAX_MESSAGE]
    structured: dict = {}
    ts = default_ts or datetime.now(UTC)
    sev = None
    msg = line
    if line.startswith("{"):
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                structured = {k: v for k, v in obj.items() if k not in ("msg", "message")}
                msg = str(obj.get("message") or obj.get("msg") or line)
                sev = obj.get("level") or obj.get("severity") or obj.get("levelname")
                t = obj.get("timestamp") or obj.get("time") or obj.get("ts")
                if isinstance(t, str):
                    ts = _parse_ts(t) or ts
        except json.JSONDecodeError:
            pass
    if sev is None:
        m = _SEV_RE.search(line[:200])
        sev = m.group(1) if m else None
        for pat, _ in _TS_PATTERNS:
            tm = pat.search(line[:64])
            if tm:
                ts = _parse_ts(tm.group(0)) or ts
                break
    severity = normalise_severity(sev)
    msg = redact(msg)
    structured = json.loads(redact(json.dumps(structured, default=str))) if structured else {}
    return ParsedLog(ts, severity, msg, signature(severity, msg), normalise(msg), structured)


def _parse_ts(s: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T", 1))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return None
