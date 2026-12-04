from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from .common import OtaUpdateStatus, require_dt, require_uuid
from .shocker import MinimalShocker, Shocker


@dataclass
class Device:
    id: UUID
    name: str
    created_on: datetime

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Device:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            created_on=require_dt(data["createdOn"]),
        )


@dataclass
class DeviceWithShockers(Device):
    """A hub together with its shockers, as returned by ``shockers.list_own()``."""

    shockers: list[Shocker]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DeviceWithShockers:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            created_on=require_dt(data["createdOn"]),
            shockers=[Shocker.from_dict(s) for s in data.get("shockers") or []],
        )


@dataclass
class DeviceWithToken(Device):
    """
    A hub as returned by ``devices.get()``.

    ``token`` is the hub's device token. It is only present when authenticated with a
    user session or an API token holding the ``devices.auth`` permission.
    """

    token: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DeviceWithToken:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            created_on=require_dt(data["createdOn"]),
            token=data.get("token"),
        )


@dataclass
class LcgNode:
    """V1 LCG assignment response."""

    fqdn: str
    country: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LcgNode:
        return cls(
            fqdn=data["fqdn"],
            country=data["country"],
        )


@dataclass
class LcgNodeV2:
    """V2 LCG assignment response."""

    host: str
    port: int
    path: str
    country: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LcgNodeV2:
        return cls(
            host=data["host"],
            port=data["port"],
            path=data["path"],
            country=data["country"],
        )


@dataclass
class LcgInfo:
    """LCG connection info for a specific device."""

    gateway: str
    country: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LcgInfo:
        return cls(
            gateway=data["gateway"],
            country=data["country"],
        )


@dataclass
class HubGateway:
    """
    The live control gateway a hub is currently connected to (GET /2/devices/{id}/lcg).
    """

    host: str
    port: int
    #: Path prefix the gateway is served under, e.g. "/gateway" (empty for root).
    path_prefix: str
    country: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HubGateway:
        return cls(
            host=data["host"],
            port=int(data.get("port") or 443),
            path_prefix=data.get("pathPrefix") or "",
            country=data.get("country") or "",
        )

    @property
    def display_url(self) -> str:
        port = "" if self.port == 443 else f":{self.port}"
        prefix = self.path_prefix.strip("/")
        return f"{self.host}{port}{'/' + prefix if prefix else ''}"

    @property
    def ws_url(self) -> str:
        """Base WebSocket URL of the gateway, without a trailing slash."""
        return f"wss://{self.display_url}"


@dataclass
class OtaUpdate:
    id: int
    started_at: datetime
    status: OtaUpdateStatus
    version: str
    message: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OtaUpdate:
        return cls(
            id=data["id"],
            started_at=require_dt(data["startedAt"]),
            status=OtaUpdateStatus(data["status"]),
            version=data["version"],
            message=data.get("message"),
        )


@dataclass
class DeviceSelf:
    """Response from GET /1/device/self (hub endpoint)."""

    id: UUID
    name: str
    shockers: list[MinimalShocker]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DeviceSelf:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            shockers=[MinimalShocker.from_dict(s) for s in data.get("shockers") or []],
        )
