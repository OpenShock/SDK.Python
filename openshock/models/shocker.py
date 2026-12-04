from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from .common import BasicUserInfo, ControlType, ShockerModelType, require_dt, require_uuid


@dataclass
class ShockerPermissions:
    vibrate: bool
    sound: bool
    shock: bool
    live: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShockerPermissions:
        return cls(
            vibrate=data["vibrate"],
            sound=data["sound"],
            shock=data["shock"],
            live=data.get("live", False),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "vibrate": self.vibrate,
            "sound": self.sound,
            "shock": self.shock,
            "live": self.live,
        }


@dataclass
class ShockerLimits:
    intensity: int | None = None
    duration: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShockerLimits:
        return cls(
            intensity=data.get("intensity"),
            duration=data.get("duration"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "intensity": self.intensity,
            "duration": self.duration,
        }


@dataclass
class Shocker:
    id: UUID
    name: str
    rf_id: int
    model: ShockerModelType
    created_on: datetime
    is_paused: bool = False
    permissions: ShockerPermissions | None = None
    limits: ShockerLimits | None = None
    #: ID of the hub this shocker belongs to. Only set by ``shockers.get()``.
    device: UUID | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Shocker:
        permissions = data.get("permissions")
        limits = data.get("limits")
        device = data.get("device")
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            rf_id=data["rfId"],
            model=ShockerModelType(data["model"]),
            created_on=require_dt(data["createdOn"]),
            is_paused=data.get("isPaused", False),
            permissions=ShockerPermissions.from_dict(permissions) if permissions else None,
            limits=ShockerLimits.from_dict(limits) if limits else None,
            device=require_uuid(device) if device else None,
        )


@dataclass
class MinimalShocker:
    id: UUID
    rf_id: int
    model: ShockerModelType

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MinimalShocker:
        return cls(
            id=require_uuid(data["id"]),
            rf_id=data["rfId"],
            model=ShockerModelType(data["model"]),
        )


@dataclass
class SharedShocker:
    """A shocker somebody else shared with you."""

    id: UUID
    name: str
    is_paused: bool
    permissions: ShockerPermissions
    limits: ShockerLimits

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SharedShocker:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            is_paused=data.get("isPaused", False),
            permissions=ShockerPermissions.from_dict(data["permissions"]),
            limits=ShockerLimits.from_dict(data["limits"]),
        )


@dataclass
class SharedDevice:
    """A hub of another user, holding the shockers they shared with you."""

    id: UUID
    name: str
    shockers: list[SharedShocker]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SharedDevice:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            shockers=[SharedShocker.from_dict(s) for s in data.get("shockers") or []],
        )


@dataclass
class ShockerOwner:
    """An entry of ``shockers.list_shared()``: a user and what they shared with you."""

    id: UUID
    name: str
    image: str
    devices: list[SharedDevice]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShockerOwner:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            image=data["image"],
            devices=[SharedDevice.from_dict(d) for d in data.get("devices") or []],
        )


@dataclass
class ControlLogSender:
    id: UUID
    name: str
    image: str
    custom_name: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ControlLogSender:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            image=data["image"],
            custom_name=data.get("customName"),
        )


@dataclass
class ShockerLog:
    id: UUID
    created_on: datetime
    type: ControlType
    controlled_by: ControlLogSender
    intensity: int
    duration: int
    live_control: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShockerLog:
        return cls(
            id=require_uuid(data["id"]),
            created_on=require_dt(data["createdOn"]),
            type=ControlType(data["type"]),
            controlled_by=ControlLogSender.from_dict(data["controlledBy"]),
            intensity=data["intensity"],
            duration=data["duration"],
            live_control=data.get("liveControl", False),
        )


@dataclass
class ShockerLogWithHub(ShockerLog):
    """A log entry of ``shockers.all_logs()``, which spans every owned shocker."""

    hub_id: UUID | None = None
    hub_name: str = ""
    shocker_id: UUID | None = None
    shocker_name: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShockerLogWithHub:
        hub_id = data.get("hubId")
        shocker_id = data.get("shockerId")
        return cls(
            id=require_uuid(data["id"]),
            created_on=require_dt(data["createdOn"]),
            type=ControlType(data["type"]),
            controlled_by=ControlLogSender.from_dict(data["controlledBy"]),
            intensity=data["intensity"],
            duration=data["duration"],
            live_control=data.get("liveControl", False),
            hub_id=require_uuid(hub_id) if hub_id else None,
            hub_name=data.get("hubName") or "",
            shocker_id=require_uuid(shocker_id) if shocker_id else None,
            shocker_name=data.get("shockerName") or "",
        )


@dataclass
class Control:
    """
    A single control command.

    ``intensity`` is 0-100, ``duration`` is in milliseconds. ``exclusive`` makes this
    command take precedence over live control for its duration.
    """

    id: str | UUID
    type: ControlType | str
    intensity: int
    duration: int
    exclusive: bool = False

    def to_dict(self) -> dict[str, Any]:
        """REST wire form (control type as string)."""
        return {
            "id": str(self.id),
            "type": ControlType(self.type).value,
            "intensity": self.intensity,
            "duration": self.duration,
            "exclusive": self.exclusive,
        }

    def to_signalr(self) -> dict[str, Any]:
        """SignalR wire form (control type as integer)."""
        d = self.to_dict()
        d["type"] = ControlType(self.type).to_int()
        return d


@dataclass
class ShareInfo:
    shared_with: BasicUserInfo
    created_on: datetime
    permissions: ShockerPermissions
    limits: ShockerLimits
    paused: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShareInfo:
        return cls(
            shared_with=BasicUserInfo.from_dict(data["sharedWith"]),
            created_on=require_dt(data["createdOn"]),
            permissions=ShockerPermissions.from_dict(data["permissions"]),
            limits=ShockerLimits.from_dict(data["limits"]),
            paused=data.get("paused", False),
        )


@dataclass
class ShareCode:
    id: UUID
    created_on: datetime

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShareCode:
        return cls(
            id=require_uuid(data["id"]),
            created_on=require_dt(data["createdOn"]),
        )
