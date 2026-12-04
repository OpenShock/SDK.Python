from __future__ import annotations

import builtins
from typing import TYPE_CHECKING
from uuid import UUID

from ..._core import unwrap, unwrap_list
from ...models import Device, DeviceWithToken, HubGateway, LcgInfo, OtaUpdate, Shocker

if TYPE_CHECKING:
    from ..client import _AsyncBaseClient


class AsyncDevicesResource:
    """Hub (device) management."""

    def __init__(self, client: _AsyncBaseClient) -> None:
        self._client = client

    async def list(self) -> builtins.list[Device]:
        """GET /1/devices — List all hubs owned by the authenticated user."""
        resp = await self._client._request("GET", "/1/devices")
        return [Device.from_dict(d) for d in unwrap_list(resp)]

    async def create(self, name: str) -> UUID:
        """POST /2/devices — Create a new hub. Returns the new hub's ID."""
        resp = await self._client._request("POST", "/2/devices", json={"name": name})
        return UUID(str(unwrap(resp)).strip().strip('"'))

    async def get(self, device_id: str | UUID) -> DeviceWithToken:
        """
        GET /1/devices/{deviceId} — Get a hub.

        The hub's device token is included when you are allowed to see it.
        """
        resp = await self._client._request("GET", f"/1/devices/{device_id}")
        return DeviceWithToken.from_dict(unwrap(resp))

    async def edit(self, device_id: str | UUID, *, name: str) -> None:
        """PATCH /1/devices/{deviceId} — Rename a hub."""
        await self._client._request("PATCH", f"/1/devices/{device_id}", json={"name": name})

    async def delete(self, device_id: str | UUID) -> None:
        """DELETE /1/devices/{deviceId} — Delete a hub."""
        await self._client._request("DELETE", f"/1/devices/{device_id}")

    async def regenerate_token(self, device_id: str | UUID) -> str:
        """PUT /1/devices/{deviceId} — Regenerate the hub's device token. Returns the new token."""
        resp = await self._client._request("PUT", f"/1/devices/{device_id}")
        return str(unwrap(resp))

    async def shockers(self, device_id: str | UUID) -> builtins.list[Shocker]:
        """GET /1/devices/{deviceId}/shockers — List the shockers of a hub."""
        resp = await self._client._request("GET", f"/1/devices/{device_id}/shockers")
        return [Shocker.from_dict(s) for s in unwrap_list(resp)]

    async def pair_code(self, device_id: str | UUID) -> str:
        """GET /1/devices/{deviceId}/pair — Generate a pair code for a hub (valid 15 minutes)."""
        resp = await self._client._request("GET", f"/1/devices/{device_id}/pair")
        return str(unwrap(resp))

    async def gateway(self, device_id: str | UUID) -> HubGateway:
        """
        GET /2/devices/{deviceId}/lcg — Get the live control gateway a hub is connected to.

        Raises :class:`~openshock.exceptions.HubOffline` when the hub is not online and
        :class:`~openshock.exceptions.HubNotFound` when it does not exist or is not yours.
        """
        resp = await self._client._request("GET", f"/2/devices/{device_id}/lcg")
        return HubGateway.from_dict(unwrap(resp))

    async def lcg_info(self, device_id: str | UUID) -> LcgInfo:
        """GET /1/devices/{deviceId}/lcg — Legacy gateway lookup. Prefer :meth:`gateway`."""
        resp = await self._client._request("GET", f"/1/devices/{device_id}/lcg")
        return LcgInfo.from_dict(unwrap(resp))

    async def ota_history(self, device_id: str | UUID) -> builtins.list[OtaUpdate]:
        """GET /1/devices/{deviceId}/ota — Get the firmware update history of a hub."""
        resp = await self._client._request("GET", f"/1/devices/{device_id}/ota")
        return [OtaUpdate.from_dict(o) for o in unwrap_list(resp)]
