"""Canonical roles.

Roles are the unit of access control. The plan (§4.1/§5.1) maps documents to
*allowed_roles*; retrieval is scoped to the caller's role(s). We keep the enum
small and stable; finer-grained sub-roles (Contract Teacher, Part-Time) map onto
these canonical roles via the IdentityProvider, so the ACL surface stays simple.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    PARENT = "parent"
    FACULTY = "faculty"
    COACH = "coach"
    ADMIN = "admin"

    @classmethod
    def from_str(cls, value: str) -> Role:
        try:
            return cls(value.strip().lower())
        except ValueError as exc:
            valid = ", ".join(r.value for r in cls)
            raise ValueError(f"Unknown role {value!r}. Valid roles: {valid}") from exc
