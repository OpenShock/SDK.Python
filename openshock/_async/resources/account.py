from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from ..._core import unwrap, unwrap_list
from ...models import CreatedToken, PermissionType, Token, User

if TYPE_CHECKING:
    from ..client import _AsyncBaseClient


def _permissions(permissions: Sequence[PermissionType | str]) -> list[str]:
    return [PermissionType(p).value for p in permissions]


class AsyncAccountResource:
    def __init__(self, client: _AsyncBaseClient) -> None:
        self._client = client

    async def user_self(self) -> User:
        """GET /1/users/self — Get the authenticated user's info."""
        resp = await self._client._request("GET", "/1/users/self")
        return User.from_dict(unwrap(resp))

    async def token_self(self) -> Token:
        """GET /1/tokens/self — Get info about the API token being used."""
        resp = await self._client._request("GET", "/1/tokens/self")
        return Token.from_dict(unwrap(resp))

    async def list_tokens(self) -> list[Token]:
        """GET /1/tokens — List all API tokens for the authenticated user."""
        resp = await self._client._request("GET", "/1/tokens")
        return [Token.from_dict(t) for t in unwrap_list(resp)]

    async def create_token(
        self,
        name: str,
        permissions: Sequence[PermissionType | str],
        valid_until: datetime | str | None = None,
    ) -> CreatedToken:
        """
        POST /1/tokens — Create a new API token.

        The returned object carries the token secret; it cannot be retrieved again later.
        """
        body: dict[str, Any] = {"name": name, "permissions": _permissions(permissions)}
        if valid_until is not None:
            body["validUntil"] = valid_until.isoformat() if isinstance(valid_until, datetime) else valid_until
        resp = await self._client._request("POST", "/1/tokens", json=body)
        return CreatedToken.from_dict(unwrap(resp))

    async def get_token(self, token_id: str | UUID) -> Token:
        """GET /1/tokens/{tokenId} — Get a token by ID."""
        resp = await self._client._request("GET", f"/1/tokens/{token_id}")
        return Token.from_dict(unwrap(resp))

    async def edit_token(
        self,
        token_id: str | UUID,
        *,
        name: str | None = None,
        permissions: Sequence[PermissionType | str] | None = None,
    ) -> None:
        """PATCH /1/tokens/{tokenId} — Edit a token's name or permissions."""
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if permissions is not None:
            body["permissions"] = _permissions(permissions)
        await self._client._request("PATCH", f"/1/tokens/{token_id}", json=body)

    async def revoke_token(self, token_id: str | UUID) -> None:
        """DELETE /1/tokens/{tokenId} — Permanently revoke a token."""
        await self._client._request("DELETE", f"/1/tokens/{token_id}")
