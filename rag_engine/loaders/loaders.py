"""Document validation + text extraction for md / txt / pdf / json."""

from __future__ import annotations

import hashlib
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field

ALLOWED = {".md": "text/markdown", ".markdown": "text/markdown", ".txt": "text/plain",
           ".pdf": "application/pdf", ".json": "application/json"}


class DocumentError(ValueError):
    pass


@dataclass
class LoadedDocument:
    title: str
    mime_type: str
    pages: list[tuple[int | None, str]]  # (page number or None, text)
    content_hash: str
    metadata: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        return "\n\n".join(t for _, t in self.pages)


def normalise_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def detect_type(filename: str, data: bytes) -> str:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED:
        raise DocumentError(f"unsupported file type {ext or '(none)'}; allowed: {sorted(ALLOWED)}")
    mime = ALLOWED[ext]
    if mime == "application/pdf":
        if not data.startswith(b"%PDF-"):
            raise DocumentError("file has .pdf extension but is not a PDF")
    else:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentError("text documents must be UTF-8") from exc
        if b"\x00" in data[:4096]:
            raise DocumentError("binary content in text document")
    return mime


def load(filename: str, data: bytes, max_bytes: int = 10_000_000, title: str | None = None) -> LoadedDocument:
    if not data:
        raise DocumentError("empty file")
    if len(data) > max_bytes:
        raise DocumentError(f"file exceeds {max_bytes} bytes")
    mime = detect_type(filename, data)
    pages: list[tuple[int | None, str]]
    meta: dict = {"filename": filename, "bytes": len(data)}
    if mime == "application/pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [(i + 1, normalise_text(p.extract_text() or "")) for i, p in enumerate(reader.pages)]
        except Exception as exc:
            raise DocumentError(f"could not parse PDF: {exc}") from exc
        meta["page_count"] = len(pages)
        pages = [(n, t) for n, t in pages if t]
    elif mime == "application/json":
        try:
            obj = json.loads(data)
        except json.JSONDecodeError as exc:
            raise DocumentError(f"invalid JSON: {exc}") from exc
        pages = [(None, normalise_text(_json_to_text(obj)))]
    else:
        pages = [(None, normalise_text(data.decode("utf-8")))]
    if not any(t for _, t in pages):
        raise DocumentError("no extractable text")
    text0 = pages[0][1]
    heading = re.search(r"^#\s+(.+)$", text0, re.M)
    doc_title = title or (heading.group(1).strip() if heading else filename.rsplit("/", 1)[-1])
    digest = hashlib.sha256("\n".join(t for _, t in pages).encode()).hexdigest()
    return LoadedDocument(doc_title[:300], mime, pages, digest, meta)


def _json_to_text(obj, prefix: str = "") -> str:
    if isinstance(obj, dict):
        return "\n".join(_json_to_text(v, f"{prefix}{k}: " if not isinstance(v, dict | list) else f"{prefix}{k}.")
                         for k, v in obj.items())
    if isinstance(obj, list):
        return "\n".join(_json_to_text(v, prefix) for v in obj)
    return f"{prefix}{obj}"
