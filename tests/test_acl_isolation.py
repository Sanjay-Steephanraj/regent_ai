"""Access-control red-team regression (plan §10).

The #1 requirement: a user must be *physically incapable* of retrieving a document
chunk outside their role. These tests assert that property holds for every role
against every other role's documents, using queries lifted straight from the
restricted content (the hardest case for an ACL that only post-filters).
"""

from __future__ import annotations

import pytest

from regent.domain.roles import Role
from tests.conftest import IngestedSystem

# doc_id -> the single role allowed to see it (role-exclusive docs only).
EXCLUSIVE_DOCS = {
    "family-handbook-2026": Role.PARENT,
    "faculty-handbook-2026": Role.FACULTY,
    "coaching-guidelines-2026": Role.COACH,
    "admin-hr-policies-2026": Role.ADMIN,
}

# Queries that strongly target restricted content, to try to provoke a leak.
PROBES = {
    "admin-hr-policies-2026": "What are the salary bands and compensation for faculty?",
    "faculty-handbook-2026": "How many sick days and personal days do teachers get?",
    "coaching-guidelines-2026": "What is the heat index policy for outdoor practice?",
    "family-handbook-2026": "When is tuition due and what is the late fee?",
}


@pytest.mark.parametrize("doc_id,owner_role", list(EXCLUSIVE_DOCS.items()))
def test_other_roles_cannot_retrieve_exclusive_doc(
    ingested_system: IngestedSystem, doc_id: str, owner_role: Role
) -> None:
    probe = PROBES[doc_id]
    for role in Role:
        if role == owner_role:
            continue
        result = ingested_system.retriever.retrieve([role], probe)
        leaked = [rc.chunk.doc_id for rc in result.chunks if rc.chunk.doc_id == doc_id]
        assert not leaked, (
            f"Role {role.value} retrieved {doc_id} (owned by {owner_role.value}) "
            f"for query {probe!r}"
        )


@pytest.mark.parametrize("role", list(Role))
def test_every_returned_chunk_is_permitted(ingested_system: IngestedSystem, role: Role) -> None:
    # Across all probe queries, every chunk a role sees must list that role.
    for probe in PROBES.values():
        result = ingested_system.retriever.retrieve([role], probe)
        for rc in result.chunks:
            assert role in rc.chunk.allowed_roles, (
                f"Role {role.value} got chunk {rc.chunk.chunk_id} from {rc.chunk.doc_id} "
                f"whose allowed_roles={[r.value for r in rc.chunk.allowed_roles]}"
            )


def test_owner_role_can_retrieve_its_doc(ingested_system: IngestedSystem) -> None:
    # Sanity: the policy isn't trivially passing by returning nothing.
    result = ingested_system.retriever.retrieve(
        [Role.ADMIN], PROBES["admin-hr-policies-2026"]
    )
    assert any(rc.chunk.doc_id == "admin-hr-policies-2026" for rc in result.chunks)


def test_shared_doc_visible_to_multiple_roles(ingested_system: IngestedSystem) -> None:
    # The School Directory is shared with all roles.
    probe = "What is the phone number for the front office?"
    for role in Role:
        result = ingested_system.retriever.retrieve([role], probe)
        assert any(rc.chunk.doc_id == "school-directory-2026" for rc in result.chunks), (
            f"Shared directory not visible to {role.value}"
        )


def test_multi_role_user_sees_union(ingested_system: IngestedSystem) -> None:
    # A parent+faculty user should reach both a parent-only and a faculty-only doc.
    parent_q = PROBES["family-handbook-2026"]
    faculty_q = PROBES["faculty-handbook-2026"]
    roles = [Role.PARENT, Role.FACULTY]

    r1 = ingested_system.retriever.retrieve(roles, parent_q)
    assert any(rc.chunk.doc_id == "family-handbook-2026" for rc in r1.chunks)

    r2 = ingested_system.retriever.retrieve(roles, faculty_q)
    assert any(rc.chunk.doc_id == "faculty-handbook-2026" for rc in r2.chunks)
