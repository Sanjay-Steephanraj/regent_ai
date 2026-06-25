"""Semantic chunking (plan §4.2: ~500-800 tokens, ~100 overlap, keep section_path).

We pack whole paragraphs into chunks up to a token budget, then carry a tail of
paragraphs into the next chunk for overlap so context isn't lost at boundaries.
Token counts use tiktoken's cl100k_base, which is a close proxy for the embedding
tokenizer and keeps chunks within model limits.
"""

from __future__ import annotations

from dataclasses import dataclass

import tiktoken

from regent.ingestion.parser import Section

_ENC = tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_ENC.encode(text))


@dataclass
class TextChunk:
    section_path: str
    text: str
    token_count: int


def _split_paragraphs(text: str) -> list[str]:
    paras = [p.strip() for p in text.split("\n\n")]
    return [p for p in paras if p]


def chunk_sections(
    sections: list[Section], *, max_tokens: int = 700, overlap_tokens: int = 100
) -> list[TextChunk]:
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    overlap_tokens = max(0, min(overlap_tokens, max_tokens - 1))

    chunks: list[TextChunk] = []
    for section in sections:
        chunks.extend(_chunk_one(section, max_tokens, overlap_tokens))
    return chunks


def _chunk_one(section: Section, max_tokens: int, overlap_tokens: int) -> list[TextChunk]:
    paras = _split_paragraphs(section.text)
    if not paras:
        return []

    # Pre-compute token counts once.
    counted = [(p, count_tokens(p)) for p in paras]

    chunks: list[TextChunk] = []
    cur: list[tuple[str, int]] = []
    cur_tokens = 0

    def emit() -> None:
        nonlocal cur, cur_tokens
        if not cur:
            return
        text = "\n\n".join(p for p, _ in cur)
        chunks.append(
            TextChunk(section_path=section.section_path, text=text, token_count=cur_tokens)
        )

    def overlap_tail() -> list[tuple[str, int]]:
        # Carry trailing paragraphs up to the overlap budget into the next chunk.
        if overlap_tokens == 0:
            return []
        tail: list[tuple[str, int]] = []
        total = 0
        for item in reversed(cur):
            if total + item[1] > overlap_tokens and tail:
                break
            tail.insert(0, item)
            total += item[1]
        return tail

    for para, ptoks in counted:
        # A single oversized paragraph is split hard on token boundaries.
        if ptoks > max_tokens:
            if cur:
                emit()
                cur, cur_tokens = [], 0
            chunks.extend(_split_oversized(section.section_path, para, max_tokens))
            continue

        if cur and cur_tokens + ptoks > max_tokens:
            emit()
            cur = overlap_tail()
            cur_tokens = sum(t for _, t in cur)

        cur.append((para, ptoks))
        cur_tokens += ptoks

    emit()
    return chunks


def _split_oversized(section_path: str, para: str, max_tokens: int) -> list[TextChunk]:
    ids = _ENC.encode(para)
    out: list[TextChunk] = []
    for start in range(0, len(ids), max_tokens):
        window = ids[start : start + max_tokens]
        out.append(
            TextChunk(
                section_path=section_path,
                text=_ENC.decode(window),
                token_count=len(window),
            )
        )
    return out
