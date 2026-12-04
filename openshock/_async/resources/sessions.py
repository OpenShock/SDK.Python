from __future__ import annotations

import builtins
from typing import TYPE_CHECKING
from uuid import UUID

from ..._core import unwrap, unwrap_list
from ...models import Session

if TYPE_CHECKING:
    from ..client import _AsyncBaseClient


class AsyncSessionsResource:
    """Login session management. These endpoints require user-session auth."""

    def __init__(self, client: _AsyncBaseClient) -> None:
        self._client = client

    async def list(self) -> builtins.list[Session]:
        """GET /1/sessions — List all login sessions."""
        resp = await self._client._request("GET", "/1/sessions")
        return [Session.from_dict(s) for s in unwrap_list(resp)]

    async def get_current(self) -> Session:
        """GET /1/sessions/self — Get the current session."""
        resp = await self._client._request("GET", "/1/sessions/self")
        return Session.from_dict(unwrap(resp))

    async def delete(self, session_id: str | UUID) -> None:
        """DELETE /1/sessions/{sessionId} — Invalidate a session."""
        await self._client._request("DELETE", f"/1/sessions/{session_id}")
