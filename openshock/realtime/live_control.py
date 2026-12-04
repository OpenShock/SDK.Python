from __future__ import annotations

import asyncio
import json
import logging
import math
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from websockets.asyncio.client import ClientConnection

from .._core import DEFAULT_BASE_URL, build_user_agent
from ..client import OpenShockClient
from ..exceptions import unwrap
from ..rest.api.hub_management import devices_get_live_control_gateway_info_v2
from ..rest.models import ControlType, LcgResponseV2
from ._events import Event
from ._transport import RetryPolicy, WebSocketSession
from ._wire import control_type as _control_type
from .models import LiveResponseType, _get

#: Ticks per second assumed until the gateway announces the real value.
DEFAULT_TPS = 10
#: A frame given to ``intake_frame`` stays active for this many ticks.
FRAME_HOLD_TICKS = 2.5

GatewayResolver = Callable[[], Awaitable["LcgResponseV2 | str"]]


def gateway_ws_url(gateway: LcgResponseV2) -> str:
    """Base WebSocket URL of a gateway, without a trailing slash."""
    port = "" if gateway.port == 443 else f":{gateway.port}"
    prefix = gateway.path_prefix.strip("/")
    return f"wss://{gateway.host}{port}{'/' + prefix if prefix else ''}"


class LiveControlRetryPolicy:
    """Reconnect immediately, then back off to 5s, 10s and finally 30s between attempts."""

    def next_delay(self, attempt: int) -> float | None:
        if attempt >= 10:
            return 30.0
        if attempt >= 3:
            return 10.0
        if attempt >= 1:
            return 5.0
        return 0.0


@dataclass
class _ShockerState:
    type: ControlType
    intensity: int
    active_until: float


class LiveControlClient(WebSocketSession):
    """
    Live control of the shockers on one hub (``/1/ws/live/{hubId}`` on the hub's gateway).

    Live control is a stream: instead of "vibrate at 30 for 1 second" you keep telling the
    hub what each shocker should be doing *right now*, several times per second. Feed the
    current value with :meth:`intake_frame` whenever your input changes (or just
    continuously); the client sends it to the gateway at the tick rate the gateway asks
    for and stops by itself shortly after you stop feeding it::

        async with LiveControlClient(hub_id, api_token="...") as live:
            await live.wait_connected()
            for intensity in range(0, 50):
                live.intake_frame(shocker_id, ControlType.VIBRATE, intensity)
                await asyncio.sleep(0.1)

    The gateway is looked up through the REST API on every connection attempt, so the
    client follows the hub when it moves to another gateway and waits (retrying) while
    the hub is offline. Pass ``gateway`` to pin a gateway, or ``gateway_resolver`` to
    supply your own lookup.

    The shockers need the *live* permission for your account.
    """

    _name = "live-control"
    _retry_initial = True

    def __init__(
        self,
        hub_id: str | UUID,
        *,
        api_token: str | None = None,
        client: OpenShockClient | None = None,
        base_url: str = DEFAULT_BASE_URL,
        gateway: LcgResponseV2 | str | None = None,
        gateway_resolver: GatewayResolver | None = None,
        tps: int | None = None,
        app_name: str | None = None,
        app_version: str | None = None,
        headers: Mapping[str, str] | None = None,
        retry_policy: RetryPolicy | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """
        Authenticate with ``api_token``, or pass an existing ``client`` to reuse its
        token, base URL and HTTP connection pool.

        ``tps`` requests a tick rate (1-10); the gateway decides and announces the final value.
        """
        super().__init__(retry_policy=retry_policy or LiveControlRetryPolicy(), logger=logger)
        if client is not None and api_token is not None:
            raise ValueError("Provide either `client` or `api_token`, not both.")
        if tps is not None and not 1 <= tps <= 10:
            raise ValueError("tps must be between 1 and 10")

        self.hub_id = UUID(str(hub_id))
        self._headers = dict(headers or {})
        self._owns_client = False
        self._api_options: dict[str, Any] = {}
        self._api: OpenShockClient | None = client

        if client is not None:
            self._headers = {**client.auth_headers, **self._headers}
        elif api_token is not None:
            self._headers = {"OpenShockToken": api_token, **self._headers}
            if gateway is None and gateway_resolver is None:
                # Created on first use and closed again in stop(), so the client can be restarted.
                self._owns_client = True
                self._api_options = {
                    "api_token": api_token,
                    "base_url": base_url,
                    "app_name": app_name,
                    "app_version": app_version,
                }
        if not any(k.lower() in ("openshocktoken", "cookie") for k in self._headers):
            raise ValueError("You must provide `api_token`, `client`, or session credentials via `headers`.")
        if gateway is None and gateway_resolver is None and self._api is None and not self._owns_client:
            raise ValueError("Without `api_token` or `client` you must provide `gateway` or `gateway_resolver`.")

        self._fixed_gateway = gateway
        self._gateway_resolver = gateway_resolver
        self._requested_tps = tps
        self._user_agent = build_user_agent(
            component="Live",
            app_name=app_name,
            app_version=app_version,
            libraries=("websockets",),
        )

        self._gateway: LcgResponseV2 | str | None = gateway
        self._tps = 0
        self._latency_ms: int | None = None
        self._hub_latency_ms: int | None = None
        self._hub_connected = False
        self._states: dict[UUID, _ShockerState] = {}
        self._ticker: asyncio.Task[None] | None = None
        self._ticks = 0  # completed tick waits, for diagnostics and tests

        #: ``()`` — the hub is connected to the gateway and accepts frames.
        self.on_hub_connected: Event[[]] = Event("on_hub_connected")
        #: ``()`` — the hub lost its connection to the gateway; frames are dropped until it is back.
        self.on_hub_not_connected: Event[[]] = Event("on_hub_not_connected")
        #: ``(latency_ms, hub_latency_ms)`` — measured round-trip time to the gateway, and gateway to hub.
        self.on_latency: Event[[int, int]] = Event("on_latency")
        #: ``(tps)`` — the gateway announced the tick rate to send frames at.
        self.on_tps: Event[[int]] = Event("on_tps")
        #: ``(response_type, data)`` — the gateway refused a frame, e.g. ``SHOCKER_PAUSED``
        #: or ``SHOCKER_MISSING_LIVE_PERMISSION``. The response does not say which shocker.
        self.on_rejected: Event[[LiveResponseType, Any]] = Event("on_rejected")

    # --- state -------------------------------------------------------------

    @property
    def gateway(self) -> LcgResponseV2 | str | None:
        """The gateway currently (or last) connected to."""
        return self._gateway

    @property
    def tps(self) -> int:
        """Ticks per second announced by the gateway; 0 while not connected."""
        return self._tps

    @property
    def latency_ms(self) -> int | None:
        """Last measured round-trip time to the gateway in milliseconds."""
        return self._latency_ms

    @property
    def hub_latency_ms(self) -> int | None:
        """Last reported latency between gateway and hub in milliseconds."""
        return self._hub_latency_ms

    @property
    def hub_connected(self) -> bool:
        """Whether the gateway currently reports the hub as connected."""
        return self._hub_connected and self.is_connected

    # --- sending -----------------------------------------------------------

    def intake_frame(
        self,
        shocker: str | UUID,
        type: ControlType | str,
        intensity: int,
        *,
        hold_for: float | None = None,
    ) -> None:
        """
        Set what ``shocker`` should currently be doing. Does not block and never raises
        for connection problems: the value is picked up by the next tick.

        The frame is repeated on every tick for a short hold window (2.5 ticks by
        default, or ``hold_for`` seconds) and then dropped, so the shocker stops when you
        stop calling this. Call it again before the window ends to keep going.
        """
        if not 0 <= intensity <= 100:
            raise ValueError("intensity must be between 0 and 100")
        control_type = _control_type(type)
        if hold_for is not None and not (math.isfinite(hold_for) and hold_for >= 0):
            raise ValueError("hold_for must be a finite, non-negative number of seconds")
        window = hold_for if hold_for is not None else FRAME_HOLD_TICKS / (self._tps or DEFAULT_TPS)
        self._states[UUID(str(shocker))] = _ShockerState(
            type=control_type,
            intensity=intensity,
            active_until=asyncio.get_running_loop().time() + window,
        )

    def release(self, shocker: str | UUID | None = None) -> None:
        """Stop sending frames for ``shocker`` right away, or for all shockers if omitted."""
        if shocker is None:
            self._states.clear()
        else:
            self._states.pop(UUID(str(shocker)), None)

    async def send_frame(self, shocker: str | UUID, type: ControlType | str, intensity: int) -> None:
        """
        Send a single frame immediately, outside the tick loop.

        Raises :class:`~openshock.exceptions.OpenShockConnectionError` when not connected.
        """
        if not 0 <= intensity <= 100:
            raise ValueError("intensity must be between 0 and 100")
        await self._send("Frame", self._frame(UUID(str(shocker)), _control_type(type), intensity))

    # --- session hooks -----------------------------------------------------

    async def start(self) -> None:
        try:
            await super().start()
        except BaseException:
            await self._close_owned_client()
            raise

    async def stop(self) -> None:
        await super().stop()
        await self._close_owned_client()

    async def _close_owned_client(self) -> None:
        if self._owns_client and self._api is not None:
            api, self._api = self._api, None
            await api.get_async_httpx_client().aclose()

    def _url_for(self, gateway: LcgResponseV2 | str) -> str:
        base = gateway_ws_url(gateway) if isinstance(gateway, LcgResponseV2) else gateway.rstrip("/")
        if "://" not in base:
            base = f"wss://{base}"
        url = f"{base}/1/ws/live/{self.hub_id}"
        if self._requested_tps is not None:
            url += f"?tps={self._requested_tps}"
        return url

    async def _resolve_gateway(self) -> LcgResponseV2 | str:
        if self._fixed_gateway is not None:
            return self._fixed_gateway
        if self._gateway_resolver is not None:
            return await self._gateway_resolver()
        if self._api is None:
            self._api = OpenShockClient(**self._api_options)
        # unwrap() raises HubOffline / HubNotFound / OpenShockAuthError from the response.
        response = await devices_get_live_control_gateway_info_v2.asyncio_detailed(self.hub_id, client=self._api)
        return unwrap(response)

    async def _open(self) -> ClientConnection:
        gateway = await self._resolve_gateway()
        self._gateway = gateway
        return await self._connect(self._url_for(gateway), self._headers, self._user_agent)

    async def _after_open(self) -> None:
        self._ticker = asyncio.create_task(self._tick_loop(), name="openshock-live-ticker")

    async def _after_close(self, error: BaseException | None) -> None:
        task, self._ticker = self._ticker, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._tps = 0
        self._hub_connected = False

    async def _handle(self, message: str) -> None:
        payload = json.loads(message)
        if not isinstance(payload, dict):
            return
        raw_type = _get(payload, "responseType")
        data = _get(payload, "data")
        kind = LiveResponseType.parse(raw_type)

        if kind is None:
            self._log.debug("Ignoring unknown live control response %r", raw_type)
        elif kind is LiveResponseType.PING:
            # The gateway closes the connection on a request without data, so always echo something.
            await self._send("Pong", data if isinstance(data, dict) else {})
        elif kind is LiveResponseType.LATENCY_ANNOUNCE:
            if isinstance(data, dict):
                self._latency_ms = int(_get(data, "ownLatency", 0))
                self._hub_latency_ms = int(_get(data, "deviceLatency", 0))
                self._emit(self.on_latency.emit, self._latency_ms, self._hub_latency_ms)
        elif kind is LiveResponseType.TPS:
            if isinstance(data, dict):
                self._tps = max(0, int(_get(data, "client", 0)))
                self._emit(self.on_tps.emit, self._tps)
        elif kind is LiveResponseType.DEVICE_CONNECTED:
            self._hub_connected = True
            self._emit(self.on_hub_connected.emit)
        elif kind is LiveResponseType.DEVICE_NOT_CONNECTED:
            self._hub_connected = False
            self._emit(self.on_hub_not_connected.emit)
        elif kind.is_rejection:
            self._emit(self.on_rejected.emit, kind, data)

    # --- internals ---------------------------------------------------------

    @staticmethod
    def _frame(shocker: UUID, control_type: ControlType, intensity: int) -> dict[str, Any]:
        return {"shocker": str(shocker), "intensity": intensity, "type": control_type.value}

    async def _send(self, request_type: str, data: Any) -> None:
        await self._send_text(json.dumps({"requestType": request_type, "data": data}, separators=(",", ":")))

    async def _tick_loop(self) -> None:
        loop = asyncio.get_running_loop()
        next_tick = loop.time()
        while True:
            tps = self._tps
            if tps <= 0:
                # Nothing may be sent before the gateway announced its tick rate.
                await asyncio.sleep(0.05)
                next_tick = loop.time()
                continue

            next_tick = max(next_tick + 1.0 / tps, loop.time())
            await asyncio.sleep(max(0.0, next_tick - loop.time()))
            self._ticks += 1

            now = loop.time()
            frames = []
            for shocker, state in list(self._states.items()):
                if state.active_until < now:
                    del self._states[shocker]
                    continue
                frames.append(self._frame(shocker, state.type, state.intensity))
            if not frames:
                continue
            try:
                await self._send("BulkFrame", frames)
            except Exception as exc:
                self._log.debug("Could not send frames: %s", exc)
