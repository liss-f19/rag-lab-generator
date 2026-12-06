"""Password login that issues the same bearer tokens as the CLI (NFR-05)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from rag_lab_generator.domain.errors import AuthenticationError, InvalidRequestError
from rag_lab_generator.domain.models import User
from rag_lab_generator.domain.ports import UserRepository
from rag_lab_generator.infrastructure.security import TokenService

# scrypt parameters (RFC 7914): about 16 MB of memory per hash.
_N, _R, _P, _LENGTH = 2**14, 8, 1, 32
MIN_PASSWORD_LENGTH = 8


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidRequestError(
            f"The password must have at least {MIN_PASSWORD_LENGTH} characters."
        )
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_LENGTH
    )
    encode = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${encode(salt).decode()}${encode(digest).decode()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


class AuthService:
    def __init__(self, users: UserRepository, tokens: TokenService) -> None:
        self._users = users
        self._tokens = tokens

    def login(self, email: str, password: str) -> tuple[User, str]:
        found = self._users.get_password_hash(email.strip().lower())
        if found is None or not verify_password(password, found[1]):
            # One message for both cases, so e-mail addresses cannot be probed.
            raise AuthenticationError("The e-mail or password is not correct.")
        user = found[0]
        return user, self._tokens.issue(user.user_id)
