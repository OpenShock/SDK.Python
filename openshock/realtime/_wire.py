"""Parsing helpers for values on the realtime wires."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Self
from uuid import UUID

from ..rest.models import ControlType

#: SignalR sends ``ControlType`` as the backend's integer value, REST and live control as its name.
CONTROL_TYPE_VALUES: dict[ControlType, int] = {
    ControlType.STOP: 0,
    ControlType.SHOCK: 1,
    ControlType.VIBRATE: 2,
    ControlType.SOUND: 3,
}
_CONTROL_TYPE_BY_VALUE = {v: k for k, v in CONTROL_TYPE_VALUES.items()}


def require_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def require_uuid(value: str) -> UUID:
    return UUID(value)


def parse_control_type(value: Any) -> ControlType | str:
    """Accept the integer or name form. Unknown values are returned as a string, never raised."""
    if isinstance(value, int) and not isinstance(value, bool):
        return _CONTROL_TYPE_BY_VALUE.get(value, str(value))
    text = str(value)
    for member in ControlType:
        if member.value.lower() == text.lower():
            return member
    return text


def control_type(value: ControlType | str) -> ControlType:
    """Coerce user input (``ControlType.SHOCK``, ``"Shock"``, ``"shock"``) to the enum."""
    parsed = parse_control_type(value)
    if not isinstance(parsed, ControlType):
        raise ValueError(f"Unknown control type {value!r}")
    return parsed


class WireEnum(StrEnum):
    """
    String enum for values SignalR sends as integers.

    Lookup accepts the integer (position in declaration order), or the name in any casing.
    Values this SDK version does not know become a pseudo-member with ``is_known`` False
    instead of raising, so a backend addition does not break event delivery.
    """

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        members = list(cls)
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return members[value] if 0 <= value < len(members) else cls._unknown(str(value))
        if isinstance(value, str):
            for member in members:
                if member.value.lower() == value.lower():
                    return member
            return cls._unknown(value)
        return None

    @classmethod
    def _unknown(cls, value: str) -> Self:
        obj = str.__new__(cls, value)
        obj._name_ = "UNKNOWN"
        obj._value_ = value
        return obj

    @property
    def is_known(self) -> bool:
        return self._name_ != "UNKNOWN"
