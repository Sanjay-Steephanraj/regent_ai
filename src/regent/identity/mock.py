"""Mock identity provider for dev/tests.

Maps a small set of dev usernames to roles. This is the default until live OIDC is
wired in Phase 4; the rest of the system is unaffected by the swap.
"""

from __future__ import annotations

from regent.domain.models import User
from regent.domain.roles import Role
from regent.identity.base import AuthError, IdentityProvider

_DEV_USERS: dict[str, User] = {
    "parent": User(user_id="u-parent", display_name="Parent User", roles=[Role.PARENT]),
    "faculty": User(user_id="u-faculty", display_name="Faculty User", roles=[Role.FACULTY]),
    "coach": User(user_id="u-coach", display_name="Coach User", roles=[Role.COACH]),
    "admin": User(user_id="u-admin", display_name="Admin User", roles=[Role.ADMIN]),
    # A multi-role user: parent who is also faculty (plan §3 union-of-docs case).
    "parent_faculty": User(
        user_id="u-pf", display_name="Parent & Faculty User", roles=[Role.PARENT, Role.FACULTY]
    ),
}


class MockIdentityProvider(IdentityProvider):
    def resolve(self, credential: str) -> User:
        user = _DEV_USERS.get(credential.strip().lower())
        if user is None:
            valid = ", ".join(_DEV_USERS)
            raise AuthError(f"Unknown dev user {credential!r}. Try one of: {valid}")
        return user
