"""Regent AI — role-aware RAG knowledge assistant.

Milestone 1 scope: document ingestion and role-filtered retrieval. Access control
is enforced *structurally* at the vector-index layer (per-role FAISS indexes), so a
caller is physically incapable of retrieving another role's chunks.
"""

__version__ = "0.1.0"
