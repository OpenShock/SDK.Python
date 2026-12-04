from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..._core import unwrap
from ...models import DeviceSelf, LcgNodeV2

if TYPE_CHECKING:
    from ..client import _AsyncBaseClient


class AsyncHubResource:
    """Endpoints called by ESP32 hubs using DeviceToken auth."""

    def __init__(self, client: _AsyncBaseClient) -> None:
        self._client = client

    async def self_info(self) -> DeviceSelf:
        """GET /1/device/self — Get info about the authenticated hub."""
        resp = await self._client._request("GET", "/1/device/self")
        return DeviceSelf.from_dict(unwrap(resp))

    async def assign_lcg(self, *, version: int | None = None) -> LcgNodeV2:
        """GET /2/device/assignLCG — Get the best LCG node for this hub (V2)."""
        params: dict[str, Any] = {}
        if version is not None:
            params["version"] = version
        resp = await self._client._request("GET", "/2/device/assignLCG", params=params or None)
        return LcgNodeV2.from_dict(unwrap(resp))

    async def pair(self, pair_code: str) -> str:
        """GET /1/device/pair/{pairCode} — Exchange a pair code for the hub's device token."""
        resp = await self._client._request("GET", f"/1/device/pair/{pair_code}")
        return str(unwrap(resp))
