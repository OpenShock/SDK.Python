# This file is generated from openshock/_async by scripts/unasync.py. Do not edit it by hand.
from __future__ import annotations

import builtins
from typing import TYPE_CHECKING
from uuid import UUID

from ..._core import unwrap, unwrap_list
from ...models import Session

if TYPE_CHECKING:
    from ..client import _BaseClient


class SessionsResource:
    """Login session management. These endpoints require user-session auth."""

    def __init__(self, client: _BaseClient) -> None:
        self._client = client

    def list(self) -> builtins.list[Session]:
        """GET /1/sessions — List all login sessions."""
        resp = self._client._request("GET", "/1/sessions")
        return [Session.from_dict(s) for s in unwrap_list(resp)]

    def get_current(self) -> Session:
        """GET /1/sessions/self — Get the current session."""
        resp = self._client._request("GET", "/1/sessions/self")
        return Session.from_dict(unwrap(resp))

    def delete(self, session_id: str | UUID) -> None:
        """DELETE /1/sessions/{sessionId} — Invalidate a session."""
        self._client._request("DELETE", f"/1/sessions/{session_id}")
