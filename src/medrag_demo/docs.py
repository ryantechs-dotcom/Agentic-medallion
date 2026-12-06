"""Uploaded manuals to corpus records, chunks and a RAG index.

Text rule (src/medrag/CLAUDE.md): parse and normalize whitespace only, never rewrite text.
Chunks use the same splitting as `medrag.corpus.chunking.chunk_structured` but are not passed
through `contracts.validate`, because the contract's `source` enum has no `custom` value.
"""

from __future__ import annotations

import copy
import io
import re
from pathlib import Path

from medrag.config import PROJECT_ROOT
from medrag.corpus.chunking import load_records, n_tokens, split_lines
from medrag.corpus.loaders import squash
from medrag.retrieval import build_retriever
from medrag_demo.workspace import Workspace

SUPPORTED = (".md", ".txt", ".pdf")
HEADING = re.compile(r"^#{1,6}\s+(.*\S)\s*$")
FENCES = ("```", "~~~")


def _clean(text: str) -> str:
    """Normalize whitespace per line and drop blank lines (line boundaries are kept)."""
    lines = (squash(line) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def _record(name: str, section: str, text: str, order: int) -> dict:
    return {"id": f"{name}#{section}", "doc": name, "section": section,
            "source": "custom", "kind": "custom_section", "title": section,
            "text": text, "order": order, "metadata": {"file": name}}


def _markdown_sections(name: str, text: str) -> list[tuple[str, str]]:
    """Return (section, text) pairs split on ATX headings; text starts with its heading.

    Lines inside ``` or ~~~ code fences are body text, never headings.
    """
    sections: list[tuple[str, list[str]]] = []
    fence = None
    for line in _clean(text).split("\n"):
        if not line:
            continue
        marker = line[:3]
        one_line = marker in FENCES and line.count(marker) >= 2  # ```code``` opens nothing
        if marker in FENCES and not one_line and (fence is None or marker == fence):
            fence = None if fence else marker
        match = HEADING.match(line) if fence is None and marker not in FENCES else None
        if match:
            sections.append((match.group(1), [line]))
        elif sections:
            sections[-1][1].append(line)
        else:
            sections.append((name, [name, line]))
    return [(section, "\n".join(lines)) for section, lines in sections]


def _pdf_pages(data: bytes) -> list[str]:
    # Lazy import (CI and non-PDF use do not need pypdf); a missing pypdf propagates.
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(data))
    return [page.extract_text() or "" for page in reader.pages]


def records_from_upload(name: str, data: bytes) -> tuple[list[dict], str | None]:
    """Parse one uploaded file into corpus records plus an optional skip message."""
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        return [], f"unsupported file type: {name} (use .md, .txt or .pdf)"
    pairs: list[tuple[str, str]] = []
    if suffix == ".pdf":
        from pypdf.errors import DependencyError, PyPdfError

        try:
            pages = _pdf_pages(data)
        except (PyPdfError, DependencyError) as exc:  # corrupt, encrypted, AES w/o crypto lib
            reason = (str(exc).strip().splitlines() or [type(exc).__name__])[0][:80]
            return [], f"could not read {name}: {reason}"
        for number, page in enumerate(pages, 1):
            body = _clean(page)
            if body:
                pairs.append((f"page {number}", f"{name} page {number}\n{body}"))
    else:
        text = data.decode("utf-8", errors="replace")
        if suffix == ".md":
            pairs = _markdown_sections(name, text)
        elif _clean(text):
            pairs = [(name, f"{name}\n{_clean(text)}")]
    used: set[str] = {section for section, _ in pairs}
    taken: set[str] = set()
    records = []
    for order, (section, body) in enumerate(pairs):
        unique, count = section, 1
        # repeated heading: suffix it, never reusing a name a heading has literally
        while unique in taken or (unique != section and unique in used):
            count += 1
            unique = f"{section} ({count})"
        taken.add(unique)
        records.append(_record(name, unique, body, order))
    if not records:
        return [], f"no extractable text in {name}"
    return records, None


def omop_target_records(config: dict) -> list[dict]:
    """Return the OMOP records of the project corpus, or [] if the corpus is missing."""
    path = PROJECT_ROOT / config["paths"]["corpus_file"]
    if not path.exists():
        return []
    return [r for r in load_records(path) if r["source"] == "omop"]


def _chunk(record: dict, chunk_id: str, text: str) -> dict:
    return {"chunk_id": chunk_id, "record_id": record["id"], "doc": record["doc"],
            "section": record["section"], "source": record["source"],
            "strategy": "structure", "text": text,
            "metadata": {**record["metadata"], "chunk_tokens": n_tokens(text)}}


def to_chunks(records: list[dict], max_tokens: int) -> list[dict]:
    """One chunk per record; a record over `max_tokens` splits into `#part<n>` chunks."""
    chunks = []
    for record in records:
        if n_tokens(record["text"]) <= max_tokens:
            chunks.append(_chunk(record, record["id"], record["text"]))
            continue
        for n, part in enumerate(split_lines(record["text"], max_tokens), 1):
            chunks.append(_chunk(record, f"{record['id']}#part{n}", part))
    return chunks


def build_index(chunks: list[dict], config: dict, embed_fn=None, kind: str | None = None):
    """Build a retriever over `chunks` (default kind from config)."""
    if not chunks:
        raise ValueError("no text to index: upload at least one manual with extractable text")
    return build_retriever(config, kind=kind, chunks=chunks, embed_fn=embed_fn)


def index_config(config: dict, ws: Workspace) -> dict:
    """The config to index `ws` with: an uploaded workspace caches its embeddings in
    `<workspace>/index`, not in the experiments' cache inside the repo (an absolute
    `index_dir` wins over PROJECT_ROOT in `medrag.retrieval.embedding_cache`)."""
    if ws.is_sample:
        return config
    out = copy.deepcopy(config)
    out["retrieval"]["index_dir"] = str(ws.root / "index")
    return out
