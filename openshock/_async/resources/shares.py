from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from ..._core import unwrap, unwrap_list
from ...models import (
    OwnPublicShare,
    PauseReason,
    PublicShare,
    ShockerLimits,
    ShockerPermissions,
)
from ...models.common import parse_pause_reason

if TYPE_CHECKING:
    from ..client import _AsyncBaseClient


class AsyncSharesResource:
    def __init__(self, client: _AsyncBaseClient) -> None:
        self._client = client

    # --- public share links ---

    async def list_public(self) -> list[OwnPublicShare]:
        """GET /1/shares/links — List all public shares owned by the user."""
        resp = await self._client._request("GET", "/1/shares/links")
        return [OwnPublicShare.from_dict(s) for s in unwrap_list(resp)]

    async def create_public(
        self,
        name: str,
        *,
        expires_on: datetime | str | None = None,
    ) -> UUID:
        """POST /1/shares/links — Create a new public share. Returns the share ID."""
        body: dict[str, Any] = {"name": name}
        if expires_on is not None:
            body["expiresOn"] = expires_on.isoformat() if isinstance(expires_on, datetime) else expires_on
        resp = await self._client._request("POST", "/1/shares/links", json=body)
        return UUID(str(unwrap(resp)).strip().strip('"'))

    async def delete_public(self, public_share_id: str | UUID) -> None:
        """DELETE /1/shares/links/{publicShareId} — Delete a public share."""
        await self._client._request("DELETE", f"/1/shares/links/{public_share_id}")

    async def public_get(self, public_share_id: str | UUID) -> PublicShare:
        """GET /1/public/shares/links/{publicShareId} — Get public share info (unauthenticated)."""
        resp = await self._client._request("GET", f"/1/public/shares/links/{public_share_id}")
        return PublicShare.from_dict(unwrap(resp))

    # --- shockers within public shares ---

    async def add_shocker(
        self,
        public_share_id: str | UUID,
        shocker_id: str | UUID,
    ) -> None:
        """POST /1/shares/links/{publicShareId}/{shockerId} — Add a shocker to a public share."""
        await self._client._request("POST", f"/1/shares/links/{public_share_id}/{shocker_id}")

    async def edit_shocker(
        self,
        public_share_id: str | UUID,
        shocker_id: str | UUID,
        *,
        permissions: ShockerPermissions,
        limits: ShockerLimits,
        cooldown: int | None = None,
    ) -> None:
        """PATCH /1/shares/links/{publicShareId}/{shockerId} — Edit a shocker within a public share."""
        body: dict[str, Any] = {
            "permissions": permissions.to_dict(),
            "limits": limits.to_dict(),
        }
        if cooldown is not None:
            body["cooldown"] = cooldown
        await self._client._request(
            "PATCH",
            f"/1/shares/links/{public_share_id}/{shocker_id}",
            json=body,
        )

    async def remove_shocker(
        self,
        public_share_id: str | UUID,
        shocker_id: str | UUID,
    ) -> None:
        """DELETE /1/shares/links/{publicShareId}/{shockerId} — Remove a shocker from a public share."""
        await self._client._request("DELETE", f"/1/shares/links/{public_share_id}/{shocker_id}")

    async def pause_shocker(
        self,
        public_share_id: str | UUID,
        shocker_id: str | UUID,
        pause: bool,
    ) -> PauseReason:
        """
        POST /1/shares/links/{publicShareId}/{shockerId}/pause — Pause or unpause a shocker
        within a public share. Returns the resulting pause reasons.
        """
        resp = await self._client._request(
            "POST",
            f"/1/shares/links/{public_share_id}/{shocker_id}/pause",
            json={"pause": pause},
        )
        return parse_pause_reason(unwrap(resp))

    # --- share codes ---

    async def link_code(self, share_code_id: str | UUID) -> None:
        """POST /1/shares/code/{shareCodeId} — Redeem a share code."""
        await self._client._request("POST", f"/1/shares/code/{share_code_id}")

    async def delete_code(self, share_code_id: str | UUID) -> None:
        """DELETE /1/shares/code/{shareCodeId} — Delete a share code."""
        await self._client._request("DELETE", f"/1/shares/code/{share_code_id}")
