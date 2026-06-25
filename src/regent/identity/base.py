"""IdentityProvider interface (plan §3).

All identity logic sits behind this so the §13 auth assumption (OIDC SSO) can be
swapped for the Ark app token, SAML, or a directory lookup by changing only the
adapter. Milestone 1 ships a mock implementation; retrieval only needs the roles.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from regent.domain.models import User


class IdentityProvider(ABC):
    @abstractmethod
    def resolve(self, credential: str) -> User:
        """Resolve an opaque credential (token, dev username, ...) to a User.

        Raises :class:`AuthError` if the credential is invalid/unknown.
        """


class AuthError(Exception):
    """Raised when a credential cannot be resolved to a valid identity."""
