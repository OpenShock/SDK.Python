# This file is generated from openshock/_async by scripts/unasync.py. Do not edit it by hand.
from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from uuid import UUID

from ..._core import unwrap, unwrap_list
from ...models import (
    Control,
    DeviceWithShockers,
    ShareCode,
    ShareInfo,
    Shocker,
    ShockerLimits,
    ShockerLog,
    ShockerLogWithHub,
    ShockerModelType,
    ShockerOwner,
    ShockerPermissions,
)

if TYPE_CHECKING:
    from ..client import _BaseClient


class ShockersResource:
    def __init__(self, client: _BaseClient) -> None:
        self._client = client

    # --- lists & info ---

    def list_own(self) -> list[DeviceWithShockers]:
        """GET /1/shockers/own — List your hubs, each with its shockers."""
        resp = self._client._request("GET", "/1/shockers/own")
        return [DeviceWithShockers.from_dict(d) for d in unwrap_list(resp)]

    def list_shared(self) -> list[ShockerOwner]:
        """GET /1/shockers/shared — List shockers shared with you, grouped by owner and hub."""
        resp = self._client._request("GET", "/1/shockers/shared")
        return [ShockerOwner.from_dict(o) for o in unwrap_list(resp)]

    def get(self, shocker_id: str | UUID) -> Shocker:
        """GET /1/shockers/{shockerId} — Get a shocker, including the ID of its hub (``.device``)."""
        resp = self._client._request("GET", f"/1/shockers/{shocker_id}")
        return Shocker.from_dict(unwrap(resp))

    # --- CRUD ---

    def register(
        self,
        *,
        name: str,
        rf_id: int,
        device: str | UUID,
        model: ShockerModelType | str,
    ) -> UUID:
        """POST /1/shockers — Register a new shocker. Returns the new shocker ID."""
        body = {
            "name": name,
            "rfId": rf_id,
            "device": str(device),
            "model": ShockerModelType(model).value,
        }
        resp = self._client._request("POST", "/1/shockers", json=body)
        return UUID(str(unwrap(resp)).strip().strip('"'))

    def edit(
        self,
        shocker_id: str | UUID,
        *,
        name: str | None = None,
        rf_id: int | None = None,
        device: str | UUID | None = None,
        model: ShockerModelType | str | None = None,
    ) -> None:
        """PATCH /1/shockers/{shockerId} — Update a shocker."""
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if rf_id is not None:
            body["rfId"] = rf_id
        if device is not None:
            body["device"] = str(device)
        if model is not None:
            body["model"] = ShockerModelType(model).value
        self._client._request("PATCH", f"/1/shockers/{shocker_id}", json=body)

    def delete(self, shocker_id: str | UUID) -> None:
        """DELETE /1/shockers/{shockerId} — Delete a shocker."""
        self._client._request("DELETE", f"/1/shockers/{shocker_id}")

    # --- control & pause ---

    def control(
        self,
        controls: Sequence[Control | dict[str, Any]] | Control,
        *,
        custom_name: str | None = None,
    ) -> None:
        """
        POST /2/shockers/control — Send control commands to shockers.

        ``custom_name`` is shown in the control logs as the sender name.

        Raises :class:`~openshock.exceptions.ShockerNotFoundOrNoAccess`,
        :class:`~openshock.exceptions.ShockerPaused` or
        :class:`~openshock.exceptions.ShockerNoPermission` (each with ``.shocker_id``)
        when the backend rejects a command.
        """
        if isinstance(controls, Control):
            controls = [controls]
        if not controls:
            raise ValueError("controls must be a non-empty sequence")

        body: dict[str, Any] = {"shocks": [c.to_dict() if isinstance(c, Control) else c for c in controls]}
        if custom_name is not None:
            body["customName"] = custom_name

        self._client._request("POST", "/2/shockers/control", json=body)

    def pause(self, shocker_id: str | UUID, pause: bool) -> bool:
        """POST /1/shockers/{shockerId}/pause — Pause or unpause a shocker. Returns the new pause state."""
        resp = self._client._request("POST", f"/1/shockers/{shocker_id}/pause", json={"pause": pause})
        data = unwrap(resp)
        return bool(data) if data is not None else pause

    # --- logs ---

    def logs(
        self,
        shocker_id: str | UUID,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[ShockerLog]:
        """GET /1/shockers/{shockerId}/logs — Get control log history."""
        params = {"offset": offset, "limit": limit}
        resp = self._client._request("GET", f"/1/shockers/{shocker_id}/logs", params=params)
        return [ShockerLog.from_dict(e) for e in unwrap_list(resp)]

    def all_logs(
        self,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[ShockerLogWithHub]:
        """GET /1/shockers/logs — Get logs across all owned shockers."""
        params = {"offset": offset, "limit": limit}
        resp = self._client._request("GET", "/1/shockers/logs", params=params)
        return [ShockerLogWithHub.from_dict(e) for e in unwrap_list(resp)]

    # --- shares ---

    def get_shares(self, shocker_id: str | UUID) -> list[ShareInfo]:
        """GET /1/shockers/{shockerId}/shares — Get all user shares for a shocker."""
        resp = self._client._request("GET", f"/1/shockers/{shocker_id}/shares")
        return [ShareInfo.from_dict(s) for s in unwrap_list(resp)]

    def create_share_code(
        self,
        shocker_id: str | UUID,
        *,
        permissions: ShockerPermissions,
        limits: ShockerLimits,
    ) -> UUID:
        """POST /1/shockers/{shockerId}/shares — Create a share code. Returns the code ID."""
        body = {
            "permissions": permissions.to_dict(),
            "limits": limits.to_dict(),
        }
        resp = self._client._request("POST", f"/1/shockers/{shocker_id}/shares", json=body)
        return UUID(str(unwrap(resp)).strip().strip('"'))

    def list_share_codes(self, shocker_id: str | UUID) -> list[ShareCode]:
        """GET /1/shockers/{shockerId}/shareCodes — List all share codes."""
        resp = self._client._request("GET", f"/1/shockers/{shocker_id}/shareCodes")
        return [ShareCode.from_dict(c) for c in unwrap_list(resp)]

    def update_share(
        self,
        shocker_id: str | UUID,
        shared_with_user_id: str | UUID,
        *,
        permissions: ShockerPermissions,
        limits: ShockerLimits,
    ) -> None:
        """PATCH /1/shockers/{shockerId}/shares/{sharedWithUserId} — Update a share's permissions and limits."""
        body = {
            "permissions": permissions.to_dict(),
            "limits": limits.to_dict(),
        }
        self._client._request(
            "PATCH",
            f"/1/shockers/{shocker_id}/shares/{shared_with_user_id}",
            json=body,
        )

    def remove_share(
        self,
        shocker_id: str | UUID,
        shared_with_user_id: str | UUID,
    ) -> None:
        """DELETE /1/shockers/{shockerId}/shares/{sharedWithUserId} — Stop sharing a shocker with a user."""
        self._client._request(
            "DELETE",
            f"/1/shockers/{shocker_id}/shares/{shared_with_user_id}",
        )

    def pause_share(
        self,
        shocker_id: str | UUID,
        shared_with_user_id: str | UUID,
        pause: bool,
    ) -> bool:
        """
        POST /1/shockers/{shockerId}/shares/{sharedWithUserId}/pause — Pause or unpause a share.
        Returns the new pause state.
        """
        resp = self._client._request(
            "POST",
            f"/1/shockers/{shocker_id}/shares/{shared_with_user_id}/pause",
            json={"pause": pause},
        )
        data = unwrap(resp)
        return bool(data) if data is not None else pause
