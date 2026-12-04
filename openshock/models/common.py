from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum, IntFlag
from typing import Any, TypeVar
from uuid import UUID

_E = TypeVar("_E", bound="WireEnum")


def parse_dt(value: str | None) -> datetime | None:
    if value is None:
        return None
    return require_dt(value)


def parse_uuid(value: str | None) -> UUID | None:
    if value is None:
        return None
    return UUID(value)


def require_dt(value: str) -> datetime:
    """Parse a required ISO-8601 datetime string (never None)."""
    value = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        # Python 3.10 only accepts 0, 3 or 6 fractional digits; .NET emits up to 7.
        return datetime.fromisoformat(_normalize_fraction(value))


def _normalize_fraction(value: str) -> str:
    head, dot, rest = value.partition(".")
    if not dot:
        return value
    digits = ""
    for ch in rest:
        if not ch.isdigit():
            break
        digits += ch
    tz = rest[len(digits) :]
    return f"{head}.{digits[:6].ljust(6, '0')}{tz}"


def require_uuid(value: str) -> UUID:
    """Parse a required UUID string (never None)."""
    return UUID(value)


class WireEnum(str, Enum):
    """
    String enum that mirrors a backend enum.

    - Members compare equal to their wire string (``ControlType.SHOCK == "Shock"``),
      so plain strings keep working wherever an enum is accepted.
    - Lookup is case-insensitive and also accepts the backend's integer value
      (SignalR sends enums as integers, REST sends them as strings).
    - Values this SDK version does not know about do not raise: they become a
      pseudo-member carrying the raw value, with ``is_known`` set to ``False``.
      This keeps older SDK versions working when the backend adds a value.
    """

    @classmethod
    def _missing_(cls, value: object) -> WireEnum | None:
        members = list(cls)
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            if 0 <= value < len(members):
                return members[value]
            return cls._unknown(str(value))
        if isinstance(value, str):
            lowered = value.lower()
            for member in members:
                if member.value.lower() == lowered or member.name.lower() == lowered:
                    return member
            if value.isdigit():
                return cls._missing_(int(value))
            return cls._unknown(value)
        return None

    @classmethod
    def _unknown(cls: type[_E], value: str) -> _E:
        obj = str.__new__(cls, value)
        obj._name_ = "UNKNOWN"
        obj._value_ = value
        return obj

    @property
    def is_known(self) -> bool:
        """False when the backend sent a value this SDK version has no member for."""
        return self._name_ != "UNKNOWN"

    def to_int(self) -> int:
        """The backend's integer value for this member (used on the SignalR wire)."""
        if not self.is_known:
            raise ValueError(f"{type(self).__name__} value {self.value!r} is not known to this SDK version")
        return list(type(self)).index(self)

    def __str__(self) -> str:
        return str(self.value)


class ControlType(WireEnum):
    STOP = "Stop"
    SHOCK = "Shock"
    VIBRATE = "Vibrate"
    SOUND = "Sound"


class ShockerModelType(WireEnum):
    CAIXIANLIN = "CaiXianlin"
    PETTRAINER = "PetTrainer"
    PETRAINER_998DR = "Petrainer998DR"
    WELLTURN_T330 = "WellturnT330"


class PermissionType(WireEnum):
    """API token permissions."""

    SHOCKERS_USE = "shockers.use"
    SHOCKERS_EDIT = "shockers.edit"
    SHOCKERS_PAUSE = "shockers.pause"
    DEVICES_EDIT = "devices.edit"
    DEVICES_AUTH = "devices.auth"
    USERSHARES_EDIT = "usershares.edit"
    USERSHARES_PAUSE = "usershares.pause"
    PUBLICSHARES_PAUSE = "publicshares.pause"
    PUBLICSHARES_EDIT = "publicshares.edit"


class RoleType(WireEnum):
    SUPPORT = "Support"
    STAFF = "Staff"
    ADMIN = "Admin"
    SYSTEM = "System"


class OtaUpdateStatus(WireEnum):
    STARTED = "Started"
    RUNNING = "Running"
    FINISHED = "Finished"
    ERROR = "Error"
    TIMEOUT = "Timeout"


class PauseReason(IntFlag):
    """Bitfield for pause reasons. Values can be OR'd together."""

    NONE = 0
    SHOCKER = 1
    USER_SHARE = 2
    PUBLIC_SHARE = 4


def parse_pause_reason(value: Any) -> PauseReason:
    """Parse a pause reason sent as an integer bitfield or as comma-separated flag names."""
    if value is None:
        return PauseReason.NONE
    if isinstance(value, int):
        return PauseReason(value)
    text = str(value).strip()
    if text.lstrip("-").isdigit():
        return PauseReason(int(text))
    names = {"none": 0, "shocker": 1, "usershare": 2, "publicshare": 4}
    result = PauseReason.NONE
    for part in text.split(","):
        result |= PauseReason(names.get(part.strip().lower().replace("_", ""), 0))
    return result


@dataclass
class BasicUserInfo:
    id: UUID
    name: str
    image: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BasicUserInfo:
        return cls(
            id=require_uuid(data["id"]),
            name=data["name"],
            image=data["image"],
        )
