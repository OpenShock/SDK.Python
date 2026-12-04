from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from .._core import DEFAULT_BASE_URL, build_user_agent
from ..rest.models import Control
from ._events import Event
from ._signalr import SignalRConnection
from ._transport import RetryPolicy, StepRetryPolicy
from ._wire import CONTROL_TYPE_VALUES, require_uuid
from .models import ControlLog, HubControlLogSender, HubOnlineState, HubUpdateType, OtaUpdateProgressTask

#: Reconnect immediately, then after 2s, 10s, and every 30s from there on.
USER_HUB_RETRY_POLICY = StepRetryPolicy((0, 2, 10, 30))


def _ws_url(base_url: str, path: str) -> str:
    base = base_url.rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        base = "ws://" + base[len("http://") :]
    return base + path


def _signalr_control(control: Control) -> dict[str, Any]:
    """SignalR wire form of a control command: the control type goes out as an integer."""
    data = control.to_dict()
    data["type"] = CONTROL_TYPE_VALUES[control.type_]
    data.setdefault("exclusive", False)
    return data


class UserHubClient(SignalRConnection):
    """
    Realtime connection to the OpenShock user hub (SignalR, ``/1/hubs/user``).

    Receives live events for your account (hub online state, executed commands, hub
    changes, firmware update progress) and can send control commands over the same
    connection::

        async with UserHubClient(api_token="...", app_name="MyApp", app_version="1.0") as hub:

            @hub.on_log
            async def on_log(sender, logs):
                for log in logs:
                    print(sender.name, log.type, log.intensity, log.shocker.name)

            await hub.control([Control(id=shocker_id, type_=ControlType.VIBRATE, intensity=30, duration=1000)])
            await hub.wait_closed()

    The connection reconnects by itself (see ``retry_policy``). A rejected or revoked
    token ends the session instead: ``on_closed`` fires with the error and
    ``wait_closed()`` raises it.

    Not to be confused with :class:`openshock.OpenShockHubClient`, the REST client a
    hub *device* uses.
    """

    _name = "user-hub"

    def __init__(
        self,
        api_token: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        app_name: str | None = None,
        app_version: str | None = None,
        headers: Mapping[str, str] | None = None,
        retry_policy: RetryPolicy | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        all_headers = dict(headers or {})
        if api_token is not None:
            all_headers["OpenShockToken"] = api_token
        if not any(k.lower() in ("openshocktoken", "cookie") for k in all_headers):
            raise ValueError("You must provide `api_token` (or session credentials via `headers`).")

        super().__init__(
            _ws_url(base_url, "/1/hubs/user"),
            headers=all_headers,
            user_agent=build_user_agent(
                component="Hub",
                app_name=app_name,
                app_version=app_version,
                libraries=("websockets",),
            ),
            retry_policy=retry_policy or USER_HUB_RETRY_POLICY,
            logger=logger,
        )

        self._connection_id: str | None = None

        #: ``(connection_id)`` — sent by the server right after (re)connecting.
        self.on_welcome: Event[[str]] = Event("on_welcome")
        #: ``(states)`` — hubs that came online or went offline. On connect you get every hub that is online.
        self.on_hub_status: Event[[list[HubOnlineState]]] = Event("on_hub_status")
        #: ``(sender, logs)`` — commands were executed on shockers you own.
        self.on_log: Event[[HubControlLogSender, list[ControlLog]]] = Event("on_log")
        #: ``(hub_id, update_type)`` — a hub or one of its shockers was created, changed or deleted.
        self.on_hub_update: Event[[UUID, HubUpdateType]] = Event("on_hub_update")
        #: ``(hub_id, update_id, version)``
        self.on_ota_install_started: Event[[UUID, int, str]] = Event("on_ota_install_started")
        #: ``(hub_id, update_id, task, progress)`` — ``progress`` is 0.0 to 1.0 within ``task``.
        self.on_ota_install_progress: Event[[UUID, int, OtaUpdateProgressTask, float]] = Event(
            "on_ota_install_progress"
        )
        #: ``(hub_id, update_id, fatal, message)``
        self.on_ota_install_failed: Event[[UUID, int, bool, str]] = Event("on_ota_install_failed")
        #: ``(hub_id, update_id)``
        self.on_ota_rollback: Event[[UUID, int]] = Event("on_ota_rollback")
        #: ``(hub_id, update_id)``
        self.on_ota_install_succeeded: Event[[UUID, int]] = Event("on_ota_install_succeeded")

        self._register("Welcome", self._recv_welcome)
        self._register("DeviceStatus", self._recv_device_status)
        self._register("Log", self._recv_log)
        self._register("DeviceUpdate", self._recv_device_update)
        self._register("OtaInstallStarted", self._recv_ota_started)
        self._register("OtaInstallProgress", self._recv_ota_progress)
        self._register("OtaInstallFailed", self._recv_ota_failed)
        self._register("OtaRollback", self._recv_ota_rollback)
        self._register("OtaInstallSucceeded", self._recv_ota_succeeded)

    @property
    def connection_id(self) -> str | None:
        """
        ID of the current connection, as announced by the server. Compare it with
        ``sender.connection_id`` in ``on_log`` to recognise your own commands.
        """
        return self._connection_id

    # --- client -> server --------------------------------------------------

    async def control(
        self,
        controls: Sequence[Control | dict[str, Any]] | Control,
        *,
        custom_name: str | None = None,
    ) -> None:
        """
        Send control commands over the hub connection.

        Unlike the REST endpoint this does not report per-shocker rejections: commands
        the server refuses (unknown shocker, paused, no permission) are dropped silently.
        Use the REST endpoint (``openshock.rest.api.shockers.shocker_send_control``) when you need that feedback.
        """
        if isinstance(controls, Control):
            controls = [controls]
        if not controls:
            raise ValueError("controls must be a non-empty sequence")
        shocks = [_signalr_control(c) if isinstance(c, Control) else c for c in controls]
        await self.invoke("ControlV2", shocks, custom_name)

    async def set_captive_portal(self, hub_id: str | UUID, enabled: bool) -> None:
        """Turn a hub's Wi-Fi setup portal on or off. Requires user-session auth; ignored for API tokens."""
        await self.invoke("CaptivePortal", str(hub_id), enabled)

    async def emergency_stop(self, hub_id: str | UUID) -> None:
        """Trigger a hub's emergency stop. Requires user-session auth; ignored for API tokens."""
        await self.invoke("EmergencyStop", str(hub_id))

    async def ota_install(self, hub_id: str | UUID, version: str) -> None:
        """Start a firmware update to ``version``. Requires user-session auth; ignored for API tokens."""
        await self.invoke("OtaInstall", str(hub_id), version)

    async def reboot(self, hub_id: str | UUID) -> None:
        """Reboot a hub. Requires user-session auth; ignored for API tokens."""
        await self.invoke("Reboot", str(hub_id))

    # --- server -> client --------------------------------------------------

    async def _after_close(self, error: BaseException | None) -> None:
        self._connection_id = None
        await super()._after_close(error)

    def _recv_welcome(self, args: list[Any]) -> None:
        self._connection_id = str(args[0])
        self._emit(self.on_welcome.emit, self._connection_id)

    def _recv_device_status(self, args: list[Any]) -> None:
        self._emit(self.on_hub_status.emit, [HubOnlineState.from_dict(s) for s in args[0] or []])

    def _recv_log(self, args: list[Any]) -> None:
        sender = HubControlLogSender.from_dict(args[0])
        logs = [ControlLog.from_dict(entry) for entry in args[1] or []]
        self._emit(self.on_log.emit, sender, logs)

    def _recv_device_update(self, args: list[Any]) -> None:
        self._emit(self.on_hub_update.emit, require_uuid(args[0]), HubUpdateType(args[1]))

    def _recv_ota_started(self, args: list[Any]) -> None:
        self._emit(self.on_ota_install_started.emit, require_uuid(args[0]), int(args[1]), str(args[2]))

    def _recv_ota_progress(self, args: list[Any]) -> None:
        self._emit(
            self.on_ota_install_progress.emit,
            require_uuid(args[0]),
            int(args[1]),
            OtaUpdateProgressTask(args[2]),
            float(args[3]),
        )

    def _recv_ota_failed(self, args: list[Any]) -> None:
        self._emit(self.on_ota_install_failed.emit, require_uuid(args[0]), int(args[1]), bool(args[2]), str(args[3]))

    def _recv_ota_rollback(self, args: list[Any]) -> None:
        self._emit(self.on_ota_rollback.emit, require_uuid(args[0]), int(args[1]))

    def _recv_ota_succeeded(self, args: list[Any]) -> None:
        self._emit(self.on_ota_install_succeeded.emit, require_uuid(args[0]), int(args[1]))
