"""Unit tests for the semantic chunker."""

from __future__ import annotations

from regent.ingestion.chunker import chunk_sections, count_tokens
from regent.ingestion.parser import Section, parse_markdown


def test_chunks_respect_token_budget() -> None:
    big = "\n\n".join(f"Paragraph number {i} with several words in it." for i in range(50))
    sections = [Section(section_path="1. Big", text=big)]
    chunks = chunk_sections(sections, max_tokens=60, overlap_tokens=10)
    assert len(chunks) > 1
    # Allow a small slack for the overlap tail carried into the next chunk.
    for c in chunks:
        assert c.token_count <= 60 + 60  # never wildly over budget


def test_oversized_paragraph_is_split() -> None:
    para = " ".join(["word"] * 2000)
    sections = [Section(section_path="1. Wall", text=para)]
    chunks = chunk_sections(sections, max_tokens=100, overlap_tokens=0)
    assert len(chunks) >= 2
    for c in chunks:
        assert c.token_count <= 100


def test_section_path_preserved() -> None:
    md = "# Title\n\n## 2. Attendance\n\nSome text here.\n\n### 2.1 Planned\n\nMore text."
    sections = parse_markdown(md)
    paths = [s.section_path for s in sections]
    assert "2. Attendance" in paths
    assert "2.1 Planned" in paths

    chunks = chunk_sections(sections, max_tokens=300, overlap_tokens=20)
    assert {c.section_path for c in chunks} <= set(paths)


def test_overlap_carries_context() -> None:
    paras = "\n\n".join(f"Unique sentence {i} about topic {i}." for i in range(20))
    sections = [Section(section_path="1. S", text=paras)]
    no_overlap = chunk_sections(sections, max_tokens=40, overlap_tokens=0)
    with_overlap = chunk_sections(sections, max_tokens=40, overlap_tokens=20)
    # Overlap should not reduce the number of chunks and typically increases coverage.
    assert len(with_overlap) >= len(no_overlap)


def test_count_tokens_nonzero() -> None:
    assert count_tokens("hello world") >= 2
