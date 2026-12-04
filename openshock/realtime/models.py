from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum
from typing import Any
from uuid import UUID

from ..rest.models import ControlType
from ._wire import WireEnum, parse_control_type, require_dt, require_uuid


def _get(data: dict[str, Any], key: str, default: Any = None) -> Any:
    """Case-insensitive lookup: the live gateway sends PascalCase, SignalR camelCase."""
    if key in data:
        return data[key]
    lowered = key.lower()
    for k, v in data.items():
        if k.lower() == lowered:
            return v
    return default


class HubUpdateType(WireEnum):
    """What changed about a hub (``UserHubClient.on_hub_update``)."""

    CREATED = "Created"
    UPDATED = "Updated"
    SHOCKER_UPDATED = "ShockerUpdated"
    DELETED = "Deleted"
    PAIRED = "Paired"


class OtaUpdateProgressTask(WireEnum):
    """Stage of a firmware update (``UserHubClient.on_ota_install_progress``)."""

    FETCHING_METADATA = "FetchingMetadata"
    PREPARING_FOR_UPDATE = "PreparingForUpdate"
    FLASHING_FILESYSTEM = "FlashingFilesystem"
    VERIFYING_FILESYSTEM = "VerifyingFilesystem"
    FLASHING_APPLICATION = "FlashingApplication"
    MARKING_APPLICATION_BOOTABLE = "MarkingApplicationBootable"
    REBOOTING = "Rebooting"


@dataclass
class HubOnlineState:
    """Online state of a hub (``UserHubClient.on_hub_status``)."""

    device: UUID
    online: bool
    firmware_version: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HubOnlineState:
        return cls(
            device=require_uuid(_get(data, "device")),
            online=bool(_get(data, "online", False)),
            firmware_version=_get(data, "firmwareVersion"),
        )


@dataclass
class BasicShockerInfo:
    id: UUID
    name: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BasicShockerInfo:
        return cls(id=require_uuid(_get(data, "id")), name=_get(data, "name", ""))


@dataclass
class HubControlLogSender:
    """Who issued the commands of a live log event."""

    id: UUID
    name: str
    image: str
    custom_name: str | None = None
    #: SignalR / HTTP connection the commands came from.
    connection_id: str = ""
    additional_items: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HubControlLogSender:
        return cls(
            id=require_uuid(_get(data, "id")),
            name=_get(data, "name", ""),
            image=_get(data, "image", ""),
            custom_name=_get(data, "customName"),
            connection_id=_get(data, "connectionId") or "",
            additional_items=dict(_get(data, "additionalItems") or {}),
        )


@dataclass
class ControlLog:
    """One executed command of a live log event."""

    shocker: BasicShockerInfo
    #: A ``ControlType``, or the raw value as a string if this SDK version does not know it.
    type: ControlType | str
    intensity: int
    duration: int
    executed_at: datetime
    live_control: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ControlLog:
        return cls(
            shocker=BasicShockerInfo.from_dict(_get(data, "shocker")),
            type=parse_control_type(_get(data, "type")),
            intensity=int(_get(data, "intensity", 0)),
            duration=int(_get(data, "duration", 0)),
            executed_at=require_dt(_get(data, "executedAt")),
            live_control=bool(_get(data, "liveControl", False)),
        )


class LiveResponseType(IntEnum):
    """Message types the live control gateway sends."""

    FRAME = 0
    TPS = 50
    DEVICE_NOT_CONNECTED = 100
    DEVICE_CONNECTED = 101
    SHOCKER_NOT_FOUND = 150
    SHOCKER_MISSING_LIVE_PERMISSION = 151
    SHOCKER_MISSING_PERMISSION = 152
    SHOCKER_PAUSED = 153
    SHOCKER_EXCLUSIVE = 154
    TOKEN_PAUSED = 155
    INVALID_DATA = 200
    REQUEST_TYPE_NOT_FOUND = 201
    PING = 1000
    LATENCY_ANNOUNCE = 1001

    @classmethod
    def parse(cls, value: Any) -> LiveResponseType | None:
        """Parse a name (any casing) or number. Returns ``None`` for unknown values."""
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            try:
                return cls(value)
            except ValueError:
                return None
        if isinstance(value, str):
            if value.isdigit():
                return cls.parse(int(value))
            wanted = value.replace("_", "").lower()
            for member in cls:
                if member.name.replace("_", "").lower() == wanted:
                    return member
        return None

    @property
    def is_rejection(self) -> bool:
        """True for responses that mean a frame or request was not accepted."""
        return 150 <= self.value < 1000
