"""Wire enums: string compatibility, integer wire form and forward compatibility."""

import json

import pytest

from openshock import Control, ControlType, PauseReason, PermissionType, ShockerModelType
from openshock.models.common import parse_pause_reason
from openshock.realtime.models import HubUpdateType, LiveResponseType


def test_members_equal_their_wire_string():
    assert ControlType.SHOCK == "Shock"
    assert str(ControlType.SHOCK) == "Shock"
    assert f"{ControlType.SHOCK}" == "Shock"
    assert json.dumps({"type": ControlType.SHOCK}) == '{"type": "Shock"}'


def test_lookup_is_case_insensitive_and_accepts_integers():
    assert ControlType("vibrate") is ControlType.VIBRATE
    assert ControlType("VIBRATE") is ControlType.VIBRATE
    assert ControlType(0) is ControlType.STOP
    assert ControlType(3) is ControlType.SOUND
    assert ControlType("2") is ControlType.VIBRATE
    assert HubUpdateType(4) is HubUpdateType.PAIRED
    assert ShockerModelType("Petrainer998DR") is ShockerModelType.PETRAINER_998DR


def test_to_int_matches_backend_values():
    assert [t.to_int() for t in ControlType] == [0, 1, 2, 3]
    assert PermissionType.PUBLICSHARES_EDIT.to_int() == 8


def test_unknown_values_do_not_raise():
    value = PermissionType("future.permission")
    assert value == "future.permission"
    assert not value.is_known
    assert PermissionType.SHOCKERS_USE.is_known
    assert ControlType(99) == "99"
    with pytest.raises(ValueError):
        value.to_int()


def test_control_wire_forms():
    control = Control(id="abc", type="vibrate", intensity=10, duration=500)
    assert control.to_dict()["type"] == "Vibrate"
    assert control.to_signalr()["type"] == 2


def test_pause_reason_parsing():
    assert parse_pause_reason(None) is PauseReason.NONE
    assert parse_pause_reason(3) == PauseReason.SHOCKER | PauseReason.USER_SHARE
    assert parse_pause_reason("5") == PauseReason.SHOCKER | PauseReason.PUBLIC_SHARE
    assert parse_pause_reason("Shocker, UserShare") == PauseReason.SHOCKER | PauseReason.USER_SHARE


def test_live_response_type_parsing():
    assert LiveResponseType.parse("TPS") is LiveResponseType.TPS
    assert LiveResponseType.parse("DeviceConnected") is LiveResponseType.DEVICE_CONNECTED
    assert LiveResponseType.parse(1000) is LiveResponseType.PING
    assert LiveResponseType.parse("Nonsense") is None
    assert LiveResponseType.SHOCKER_PAUSED.is_rejection
    assert not LiveResponseType.PING.is_rejection
