from __future__ import annotations

from typing import TYPE_CHECKING

from ..._core import unwrap
from ...models import BackendInfo, Stats

if TYPE_CHECKING:
    from ..client import _AsyncBaseClient


class AsyncMetaResource:
    def __init__(self, client: _AsyncBaseClient) -> None:
        self._client = client

    async def backend_info(self) -> BackendInfo:
        """GET /1 — Returns backend version and metadata."""
        resp = await self._client._request("GET", "/1")
        return BackendInfo.from_any(unwrap(resp))

    async def online_stats(self) -> Stats:
        """GET /1/public/stats — Returns online device/shocker counts."""
        resp = await self._client._request("GET", "/1/public/stats")
        return Stats.from_any(unwrap(resp))
