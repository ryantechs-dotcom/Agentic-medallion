"""Tests for medrag_demo.docs: uploaded manuals to chunks and a RAG index."""

from __future__ import annotations

import copy
import io

import pytest

from medrag.config import load_config
from medrag_demo import docs


def _pdf_with_text(pages: list[str]) -> bytes:
    """Build a minimal PDF by hand (one Helvetica text line per page)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        page_id = len(objects) + 1
        kids.append(f"{page_id} 0 R")
        stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET"
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
              f"startxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def _blank_pdf() -> bytes:
    pypdf = pytest.importorskip("pypdf")
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.fixture(scope="module")
def config():
    return load_config("c4_rag_verify")


def test_markdown_split_by_heading():
    records, skipped = docs.records_from_upload("m.md", b"# A\nalpha\n## B\nbeta")
    assert skipped is None
    assert [r["section"] for r in records] == ["A", "B"]
    assert records[0]["text"].startswith("# A")
    assert records[1]["text"].startswith("## B")
    assert records[0]["id"] == "m.md#A"
    assert records[0]["source"] == "custom" and records[0]["kind"] == "custom_section"
    assert records[0]["metadata"] == {"file": "m.md"}


def test_text_file_is_one_record():
    records, _ = docs.records_from_upload("n.txt", b"hello   world\n\n\nsecond  line")
    assert len(records) == 1
    assert records[0]["section"] == "n.txt"
    assert "hello world" in records[0]["text"]


def test_empty_file_is_skipped():
    assert docs.records_from_upload("e.txt", b"  \n ") == ([], "no extractable text in e.txt")


def test_pdf_pages():
    pytest.importorskip("pypdf")
    records, skipped = docs.records_from_upload(
        "x.pdf", _pdf_with_text(["first page text", "second page text"]))
    assert skipped is None
    assert [r["section"] for r in records] == ["page 1", "page 2"]
    assert "second page text" in records[1]["text"]


def test_pdf_without_text_is_skipped():
    assert docs.records_from_upload("blank.pdf", _blank_pdf()) == (
        [], "no extractable text in blank.pdf")


def test_long_record_is_split(config):
    max_tokens = config["retrieval"]["max_chunk_tokens"]
    body = "\n".join(" ".join(["w"] * 10) for _ in range(3 * max_tokens // 10))
    records = [{"id": "d#S", "doc": "d", "section": "S", "source": "custom",
                "kind": "custom_section", "title": "S", "text": f"# S\n{body}", "order": 0,
                "metadata": {"file": "d"}}]
    chunks = docs.to_chunks(records, max_tokens)
    assert len(chunks) >= 3
    assert all(c["text"].startswith("# S\n") for c in chunks)
    assert chunks[0]["chunk_id"] == "d#S#part1"
    assert chunks[0]["strategy"] == "structure" and chunks[0]["record_id"] == "d#S"


def test_short_record_keeps_its_id(config):
    records, _ = docs.records_from_upload("m.md", b"# A\nalpha")
    chunks = docs.to_chunks(records, config["retrieval"]["max_chunk_tokens"])
    assert [c["chunk_id"] for c in chunks] == ["m.md#A"]


def test_build_index_bm25_search(config):
    records, _ = docs.records_from_upload(
        "m.md", b"# A\nalpha gamma\n# B\nbeta delta\n# C\nepsilon zeta")
    chunks = docs.to_chunks(records, config["retrieval"]["max_chunk_tokens"])
    retriever = docs.build_index(chunks, config, kind="bm25")
    hits = retriever.search("beta", 3)
    assert hits[0]["section"] == "B"


def test_build_index_no_chunks(config):
    with pytest.raises(ValueError, match="no text"):
        docs.build_index([], config)


def test_omop_target_records_missing_corpus(config):
    cfg = {**config, "paths": {**config["paths"], "corpus_file": "no/such/corpus.jsonl"}}
    assert docs.omop_target_records(cfg) == []


def test_corrupt_pdf_is_skipped_with_message():
    pytest.importorskip("pypdf")
    records, message = docs.records_from_upload("bad.pdf", b"%PDF-1.4 garbage")
    assert records == []
    assert message.startswith("could not read bad.pdf: ")


def test_unsupported_suffix_is_skipped():
    assert docs.records_from_upload("manual.docx", b"PK\x03\x04") == (
        [], "unsupported file type: manual.docx (use .md, .txt or .pdf)")


def test_encrypted_pdf_is_skipped_with_message():
    pypdf = pytest.importorskip("pypdf")
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("pw")
    buffer = io.BytesIO()
    writer.write(buffer)
    records, message = docs.records_from_upload("enc.pdf", buffer.getvalue())
    assert records == []
    assert message.startswith("could not read enc.pdf: ")


def test_uploaded_manuals_cache_embeddings_in_the_workspace(config, tmp_path, monkeypatch):
    import numpy as np

    import medrag.retrieval as retrieval
    from medrag.config import PROJECT_ROOT
    from medrag_demo import workspace

    monkeypatch.setattr(retrieval, "load_embedder",
                        lambda name: lambda texts: np.ones((len(texts), 4)))
    ws = workspace.Workspace(root=tmp_path / "ws", db_path=tmp_path / "ws" / "w.duckdb",
                             schemas=["bronze"], is_sample=False)
    records, _ = docs.records_from_upload("m.md", b"# A\nalpha\n# B\nbeta")
    chunks = docs.to_chunks(records, config["retrieval"]["max_chunk_tokens"])
    before = copy.deepcopy(config)
    ws_config = docs.index_config(config, ws)
    cache = retrieval.embedding_cache(ws_config, chunks)
    assert cache.parent == tmp_path / "ws" / "index"
    docs.build_index(chunks, ws_config, kind="dense")
    assert cache.is_file()
    assert config == before  # the shared config is not changed
    sample = workspace.Workspace(root=tmp_path / "s", db_path=tmp_path / "p.duckdb",
                                 schemas=["s"], is_sample=True)
    assert retrieval.embedding_cache(docs.index_config(config, sample), chunks).parent == (
        PROJECT_ROOT / config["retrieval"]["index_dir"])


def test_headings_inside_code_fences_are_body_text():
    text = b"# A\n```\n# not a heading\n```\n~~~\n## nor this\n~~~\n# B\nbeta"
    records, _ = docs.records_from_upload("f.md", text)
    assert [r["section"] for r in records] == ["A", "B"]
    assert "# not a heading" in records[0]["text"] and "## nor this" in records[0]["text"]


def test_one_line_fence_does_not_hide_later_headings():
    records, _ = docs.records_from_upload("o.md", b"# A\n```x = 1```\n# B\nbeta")
    assert [r["section"] for r in records] == ["A", "B"]


def test_repeated_headings_never_collide():
    records, _ = docs.records_from_upload("r.md", b"# B (2)\none\n# B\ntwo\n# B\nthree")
    ids = [r["id"] for r in records]
    assert len(ids) == len(set(ids)) == 3
    assert ids[0] == "r.md#B (2)" and ids[1] == "r.md#B"


def test_heading_only_section_is_kept():
    records, _ = docs.records_from_upload("h.md", b"# Empty\n# Full\nbody")
    assert [r["section"] for r in records] == ["Empty", "Full"]


def test_pdf_error_without_message_names_the_error(monkeypatch):
    pypdf = pytest.importorskip("pypdf")
    from pypdf.errors import PyPdfError

    def broken(stream):
        raise PyPdfError("")

    monkeypatch.setattr(pypdf, "PdfReader", broken)
    assert docs.records_from_upload("x.pdf", b"%PDF-1.4") == (
        [], "could not read x.pdf: PyPdfError")
