from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from .api_service import ApiError


@dataclass(frozen=True)
class AuthUser:
    id: str
    username: str
    name: str
    role: str

    def to_payload(self) -> dict[str, str]:
        return {
            "id": self.id,
            "username": self.username,
            "name": self.name,
            "role": self.role,
        }


class AuthService:
    def __init__(self):
        self._admin = AuthUser(
            id="user-admin",
            username="admin",
            name="AutoEmb Admin",
            role="admin",
        )
        self._tokens: dict[str, AuthUser] = {}

    def login(self, payload: dict[str, str]) -> dict[str, object]:
        if payload.get("username") != "admin" or payload.get("password") != "admin123":
            raise ApiError("AUTH_INVALID_CREDENTIALS", "Invalid username or password.")

        token = f"dev.jwt.{uuid4().hex}"
        self._tokens[token] = self._admin
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": 28800,
            "user": self._admin.to_payload(),
        }

    def me(self, authorization: str | None) -> dict[str, object]:
        user = self._require_user(authorization)
        return {"user": user.to_payload()}

    def logout(self, authorization: str | None) -> dict[str, bool]:
        token = self._parse_bearer_token(authorization)
        self._tokens.pop(token, None)
        return {"ok": True}

    def _require_user(self, authorization: str | None) -> AuthUser:
        token = self._parse_bearer_token(authorization)
        try:
            return self._tokens[token]
        except KeyError as exc:
            raise ApiError("AUTH_UNAUTHORIZED", "Authentication token is missing or invalid.") from exc

    def _parse_bearer_token(self, authorization: str | None) -> str:
        if not authorization:
            raise ApiError("AUTH_UNAUTHORIZED", "Authentication token is missing or invalid.")
        prefix = "Bearer "
        if not authorization.startswith(prefix):
            raise ApiError("AUTH_UNAUTHORIZED", "Authentication token must use Bearer scheme.")
        return authorization[len(prefix):].strip()

