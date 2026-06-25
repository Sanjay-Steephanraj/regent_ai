"""Postgres-backed metadata store (plan §2/§4.2).

Holds the chunk -> doc/section/allowed_roles map keyed by FAISS vector id. On each
retrieval hit we join here to produce citations. Uses SQLAlchemy 2.0 + psycopg3.

`allowed_roles` is denormalized onto the chunk row purely for audit/debug and
defense-in-depth checks; it is NOT the enforcement mechanism — the per-role FAISS
partitioning is (§5.1). We keep both so a bug in one can be caught by the other.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Integer,
    Sequence,
    String,
    Text,
    create_engine,
    delete,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from regent.domain.models import Chunk
from regent.domain.roles import Role
from regent.metadata.base import MetadataStore

_CHUNK_ID_SEQ = Sequence("chunk_id_seq")


class Base(DeclarativeBase):
    pass


class ChunkRow(Base):
    __tablename__ = "chunks"

    chunk_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    doc_id: Mapped[str] = mapped_column(String(256), index=True)
    title: Mapped[str] = mapped_column(String(512))
    version: Mapped[str] = mapped_column(String(64))
    section_path: Mapped[str] = mapped_column(String(512), default="")
    text: Mapped[str] = mapped_column(Text)
    allowed_roles: Mapped[list[str]] = mapped_column(JSONB)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    source_uri: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    def to_chunk(self) -> Chunk:
        return Chunk(
            chunk_id=self.chunk_id,
            doc_id=self.doc_id,
            title=self.title,
            version=self.version,
            section_path=self.section_path,
            text=self.text,
            allowed_roles=[Role(r) for r in self.allowed_roles],
            token_count=self.token_count,
            source_uri=self.source_uri,
        )


class PostgresMetadataStore(MetadataStore):
    def __init__(self, database_url: str) -> None:
        self._engine = create_engine(database_url, future=True, pool_pre_ping=True)

    def init_schema(self) -> None:
        Base.metadata.create_all(self._engine)
        with self._engine.begin() as conn:
            conn.execute(text("CREATE SEQUENCE IF NOT EXISTS chunk_id_seq START 1"))

    def upsert_chunks(self, chunks: list[Chunk]) -> None:
        if not chunks:
            return
        rows = [
            {
                "chunk_id": c.chunk_id,
                "doc_id": c.doc_id,
                "title": c.title,
                "version": c.version,
                "section_path": c.section_path,
                "text": c.text,
                "allowed_roles": [r.value for r in c.allowed_roles],
                "token_count": c.token_count,
                "source_uri": c.source_uri,
            }
            for c in chunks
        ]
        stmt = pg_insert(ChunkRow).values(rows)
        update_cols = {
            c.name: stmt.excluded[c.name]
            for c in ChunkRow.__table__.columns
            if c.name != "chunk_id"
        }
        stmt = stmt.on_conflict_do_update(index_elements=["chunk_id"], set_=update_cols)
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get_chunks(self, chunk_ids: list[int]) -> dict[int, Chunk]:
        if not chunk_ids:
            return {}
        with Session(self._engine) as session:
            rows = session.scalars(
                select(ChunkRow).where(ChunkRow.chunk_id.in_(chunk_ids))
            ).all()
            return {row.chunk_id: row.to_chunk() for row in rows}

    def next_chunk_id(self) -> int:
        with self._engine.begin() as conn:
            return int(conn.execute(text("SELECT nextval('chunk_id_seq')")).scalar_one())

    def clear(self) -> None:
        with self._engine.begin() as conn:
            conn.execute(delete(ChunkRow))
            conn.execute(text("ALTER SEQUENCE chunk_id_seq RESTART WITH 1"))
