"""Per-role FAISS vector store (plan §5.1 default).

One FAISS index per role. A search only ever loads/touches the index(es) for the
caller's role(s), so a user is *physically incapable* of retrieving another role's
vectors — the strongest isolation. Shared documents (e.g. School Directory) are
written into every permitted role's index at ingest time.

Index type: ``IndexIDMap2`` over ``IndexFlatIP``. Vectors are L2-normalized before
add and search, so inner product equals cosine similarity. Flat is exact and ideal
at school-scale; swap to IVF/HNSW behind this class only if the KB outgrows it.
"""

from __future__ import annotations

import json
from pathlib import Path

import faiss
import numpy as np

from regent.domain.roles import Role
from regent.logging import get_logger
from regent.vectorstore.base import SearchHit, VectorIndex

log = get_logger(__name__)

_MANIFEST = "manifest.json"


def _normalize(vectors: np.ndarray) -> np.ndarray:
    vectors = np.ascontiguousarray(vectors, dtype=np.float32)
    faiss.normalize_L2(vectors)
    return vectors


class FaissVectorIndex(VectorIndex):
    """Role-partitioned FAISS index persisted to a directory."""

    def __init__(self, index_dir: Path, dim: int, model_id: str) -> None:
        self._dir = Path(index_dir)
        self._dim = dim
        self._model_id = model_id
        self._indexes: dict[Role, faiss.Index] = {}
        self._dir.mkdir(parents=True, exist_ok=True)

    # ── construction helpers ────────────────────────────────────────────────
    def _new_index(self) -> faiss.Index:
        return faiss.IndexIDMap2(faiss.IndexFlatIP(self._dim))

    def _index_for(self, role: Role) -> faiss.Index:
        idx = self._indexes.get(role)
        if idx is None:
            idx = self._new_index()
            self._indexes[role] = idx
        return idx

    def _path_for(self, role: Role) -> Path:
        return self._dir / f"{role.value}.faiss"

    # ── VectorIndex API ──────────────────────────────────────────────────────
    def add(self, role: Role, chunk_id: int, vector: list[float]) -> None:
        if len(vector) != self._dim:
            raise ValueError(
                f"vector dim {len(vector)} != index dim {self._dim} "
                f"(embedding model mismatch?)"
            )
        vec = _normalize(np.asarray([vector], dtype=np.float32))
        ids = np.asarray([chunk_id], dtype=np.int64)
        self._index_for(role).add_with_ids(vec, ids)

    def search(
        self, roles: list[Role], query_vector: list[float], top_k: int
    ) -> list[SearchHit]:
        if top_k <= 0:
            return []
        q = _normalize(np.asarray([query_vector], dtype=np.float32))

        # De-dup across the caller's role indexes, keeping the best score per chunk.
        best: dict[int, float] = {}
        for role in dict.fromkeys(roles):  # unique, order-preserving
            idx = self._indexes.get(role)
            if idx is None or idx.ntotal == 0:
                continue
            k = min(top_k, idx.ntotal)
            scores, ids = idx.search(q, k)
            for score, cid in zip(scores[0], ids[0], strict=True):
                if cid == -1:
                    continue
                cid_i = int(cid)
                if cid_i not in best or score > best[cid_i]:
                    best[cid_i] = float(score)

        hits = [SearchHit(chunk_id=cid, score=sc) for cid, sc in best.items()]
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]

    def persist(self) -> None:
        for role, idx in self._indexes.items():
            faiss.write_index(idx, str(self._path_for(role)))
        roles_counts: dict[str, int] = {
            r.value: int(i.ntotal) for r, i in self._indexes.items()
        }
        manifest = {"dim": self._dim, "model_id": self._model_id, "roles": roles_counts}
        (self._dir / _MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        log.info("faiss.persisted", dir=str(self._dir), **roles_counts)

    def reset(self) -> None:
        self._indexes.clear()
        for p in self._dir.glob("*.faiss"):
            p.unlink()
        (self._dir / _MANIFEST).unlink(missing_ok=True)

    # ── loading ───────────────────────────────────────────────────────────────
    @classmethod
    def load(cls, index_dir: Path, dim: int, model_id: str) -> FaissVectorIndex:
        """Load persisted indexes from disk, validating dim/model compatibility."""
        store = cls(index_dir, dim, model_id)
        manifest_path = store._dir / _MANIFEST
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest.get("dim") != dim:
                raise ValueError(
                    f"Index dim {manifest.get('dim')} != configured dim {dim}. "
                    "Re-ingest, or align REGENT_EMBEDDING_DIM with the built index."
                )
            if manifest.get("model_id") != model_id:
                log.warning(
                    "faiss.model_mismatch",
                    built_with=manifest.get("model_id"),
                    current=model_id,
                    note="query embeddings must come from the same model used at ingest",
                )
        for role in Role:
            path = store._path_for(role)
            if path.exists():
                store._indexes[role] = faiss.read_index(str(path))
        return store

    def total(self) -> int:
        return sum(int(i.ntotal) for i in self._indexes.values())
