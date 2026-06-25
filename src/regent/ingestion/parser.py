"""Structure-preserving document parsing (plan §4.2).

We extract a document into ordered (section_path, text) sections so citations name
the right section. Markdown is parsed by heading hierarchy. PDF/DOCX fall back to a
flat extraction; a layout-aware parser can slot in behind this interface later
without touching the rest of ingestion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


@dataclass
class Section:
    """A contiguous run of text under one heading path."""

    section_path: str  # deepest heading title, e.g. "2.1 Planned Absences"
    text: str


def parse_file(path: Path) -> list[Section]:
    suffix = path.suffix.lower()
    if suffix in {".md", ".markdown", ".txt"}:
        return parse_markdown(path.read_text(encoding="utf-8"))
    if suffix == ".pdf":
        return _parse_pdf(path)
    if suffix == ".docx":
        return _parse_docx(path)
    raise ValueError(f"Unsupported document type: {path.suffix} ({path})")


def parse_markdown(content: str) -> list[Section]:
    """Split markdown into sections keyed by the nearest level>=2 heading.

    The level-1 heading is treated as the document title and not used as a section.
    Content before the first sub-heading is filed under "Overview".
    """
    sections: list[Section] = []
    current_title = "Overview"
    buffer: list[str] = []

    def flush() -> None:
        text = _clean("\n".join(buffer))
        if text:
            sections.append(Section(section_path=current_title, text=text))
        buffer.clear()

    for line in content.splitlines():
        m = _HEADING_RE.match(line)
        if not m:
            buffer.append(line)
            continue
        level = len(m.group(1))
        title = m.group(2).strip()
        if level == 1:
            # Document title; start the body fresh.
            flush()
            current_title = "Overview"
            continue
        flush()
        current_title = title

    flush()
    return sections


def _clean(text: str) -> str:
    # Collapse 3+ blank lines, strip trailing whitespace, trim ends.
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(line.rstrip() for line in text.splitlines())
    return text.strip()


def _parse_pdf(path: Path) -> list[Section]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts = []
    for i, page in enumerate(reader.pages, start=1):
        page_text = _clean(page.extract_text() or "")
        if page_text:
            parts.append(Section(section_path=f"p.{i}", text=page_text))
    return parts


def _parse_docx(path: Path) -> list[Section]:
    import docx  # python-docx

    document = docx.Document(str(path))
    sections: list[Section] = []
    current_title = "Overview"
    buffer: list[str] = []

    def flush() -> None:
        text = _clean("\n".join(buffer))
        if text:
            sections.append(Section(section_path=current_title, text=text))
        buffer.clear()

    for para in document.paragraphs:
        style = (para.style.name or "").lower() if para.style else ""
        text = para.text.strip()
        if not text:
            buffer.append("")
            continue
        if style.startswith("heading"):
            flush()
            current_title = text
        elif style == "title":
            flush()
            current_title = "Overview"
        else:
            buffer.append(text)
    flush()
    return sections
