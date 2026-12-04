"""LiveControlClient against a fake gateway: gateway lookup, ticking, ping/pong, retries."""

import asyncio
from uuid import UUID

import httpx2
import pytest

from openshock import HubNotFound, OpenShockAuthError, OpenShockClient
from openshock.realtime import ConnectionState, LiveControlClient, LiveResponseType, StepRetryPolicy
from openshock.rest.models import ControlType, LcgResponseV2

from .fakes import TOKEN, FakeLiveGateway, eventually

HUB = "11111111-1111-1111-1111-111111111111"
SHOCKER = "22222222-2222-2222-2222-222222222222"
OTHER = "44444444-4444-4444-4444-444444444444"

FAST = StepRetryPolicy((0, 0.01))


def make(server: FakeLiveGateway, token: str = TOKEN, **kwargs) -> LiveControlClient:
    kwargs.setdefault("retry_policy", FAST)
    kwargs.setdefault("gateway", server.ws_url)
    return LiveControlClient(HUB, api_token=token, **kwargs)


async def test_connects_and_learns_tps():
    async with FakeLiveGateway(tps=8) as server:
        live = make(server, tps=8, app_name="Tests", app_version="1.0")
        events: list[str] = []
        live.on_hub_connected(lambda: events.append("hub"))
        live.on_tps(lambda tps: events.append(f"tps:{tps}"))

        async with live:
            await live.wait_connected(3)
            await eventually(lambda: len(events) == 2)
            assert live.tps == 8
            assert live.hub_connected
            assert live.state is ConnectionState.CONNECTED

            request = server.requests[0]
            assert request.path == f"/1/ws/live/{HUB}?tps=8"
            assert request.headers["User-Agent"].startswith("OpenShock.SDK.Python.Live/")

        assert events == ["tps:8", "hub"]
        assert live.tps == 0 and not live.hub_connected


async def ticks(live: LiveControlClient, count: int) -> None:
    """Wait for ``count`` more ticks to complete, plus time for what they sent to arrive."""
    target = live._ticks + count
    await eventually(lambda: live._ticks >= target)
    await asyncio.sleep(0.05)


async def test_frames_are_sent_each_tick_and_expire():
    async with FakeLiveGateway(tps=10) as server, make(server) as live:
        await eventually(lambda: live.tps == 10)
        live.intake_frame(SHOCKER, ControlType.VIBRATE, 40, hold_for=0.6)
        live.intake_frame(OTHER, "shock", 5, hold_for=0.6)
        # Repeated on every tick while held...
        await eventually(lambda: len(server.frames()) >= 2)
        # ...and dropped by the first tick after the hold window.
        await eventually(lambda: not live._states)

        frames = server.frames()
        assert frames[0] == [
            {"shocker": SHOCKER, "intensity": 40, "type": "Vibrate"},
            {"shocker": OTHER, "intensity": 5, "type": "Shock"},
        ]
        # Nothing more is sent once the frames expired.
        await ticks(live, 2)
        count = len(server.frames())
        await ticks(live, 3)
        assert len(server.frames()) == count


async def test_latest_value_wins_and_release_stops():
    async with FakeLiveGateway(tps=10) as server, make(server) as live:
        await eventually(lambda: live.tps == 10)
        live.intake_frame(SHOCKER, ControlType.VIBRATE, 10, hold_for=5)
        live.intake_frame(SHOCKER, ControlType.VIBRATE, 20, hold_for=5)
        await eventually(lambda: server.frames())
        assert server.frames()[0] == [{"shocker": SHOCKER, "intensity": 20, "type": "Vibrate"}]

        live.release(SHOCKER)
        await ticks(live, 2)
        count = len(server.frames())
        await ticks(live, 3)
        assert len(server.frames()) == count


async def test_send_frame_is_immediate():
    async with FakeLiveGateway() as server, make(server) as live:
        await live.wait_connected(3)
        await live.send_frame(SHOCKER, ControlType.SOUND, 7)
        await eventually(lambda: server.received)
        assert server.received[0] == {
            "requestType": "Frame",
            "data": {"shocker": SHOCKER, "intensity": 7, "type": "Sound"},
        }


async def test_ping_is_answered_and_latency_reported():
    async with FakeLiveGateway() as server:
        live = make(server)
        latencies: list[tuple[int, int]] = []
        live.on_latency(lambda own, hub: latencies.append((own, hub)))
        async with live:
            await live.wait_connected(3)
            await server.send("Ping", {"Timestamp": 123456})
            await eventually(lambda: latencies)
            assert server.received[0] == {"requestType": "Pong", "data": {"Timestamp": 123456}}
            assert latencies == [(12, 3)]
            assert live.latency_ms == 12 and live.hub_latency_ms == 3

            # A ping without data must still get a pong carrying data, or the gateway closes us.
            await server.send("Ping", None)
            await eventually(lambda: len(latencies) == 2)
            assert live.is_connected


async def test_rejections_and_hub_state_events():
    async with FakeLiveGateway() as server:
        live = make(server)
        rejected: list[tuple[LiveResponseType, object]] = []
        hub_events: list[str] = []
        live.on_rejected(lambda kind, data: rejected.append((kind, data)))
        live.on_hub_not_connected(lambda: hub_events.append("down"))
        live.on_hub_connected(lambda: hub_events.append("up"))
        async with live:
            await eventually(lambda: hub_events == ["up"])
            await server.send("ShockerPaused")
            await server.send("ShockerExclusive", "2024-06-01T12:00:00Z")
            await server.send("SomethingFromTheFuture", {"x": 1})
            await server.send("DeviceNotConnected")
            await eventually(lambda: hub_events == ["up", "down"])
            assert not live.hub_connected
            await server.send("DeviceConnected")
            await eventually(lambda: hub_events == ["up", "down", "up"])

        assert rejected == [
            (LiveResponseType.SHOCKER_PAUSED, None),
            (LiveResponseType.SHOCKER_EXCLUSIVE, "2024-06-01T12:00:00Z"),
        ]


async def test_waits_for_an_offline_hub():
    async with FakeLiveGateway() as server:
        server.reject_with = [
            (404, "Websocket.LiveControl.HubNotConnected"),
            (412, "Websocket.LiveControl.HubLifetimeBusy"),
        ]
        live = make(server)
        reconnecting: list[BaseException | None] = []
        live.on_reconnecting(reconnecting.append)

        await live.start()  # does not raise: an offline hub is a reason to wait, not an error
        assert live.state is not ConnectionState.CONNECTED
        await live.wait_connected(3)
        assert len(server.requests) == 3
        await eventually(lambda: reconnecting)
        await live.stop()


async def test_unknown_hub_and_bad_token_are_fatal():
    async with FakeLiveGateway() as server:
        server.reject_with = [(404, "Websocket.LiveControl.HubNotFound")]
        with pytest.raises(HubNotFound):
            await make(server).start()
        with pytest.raises(OpenShockAuthError):
            await make(server, token="wrong").start()


async def test_reconnects_and_resumes_sending():
    async with FakeLiveGateway(tps=10) as server, make(server) as live:
        await eventually(lambda: live.tps == 10)
        await server.drop_connections()
        await eventually(lambda: len(server.requests) == 2 and live.tps == 10)
        live.intake_frame(SHOCKER, ControlType.VIBRATE, 15, hold_for=1)
        await eventually(lambda: server.frames())


async def test_gateway_is_resolved_on_every_attempt():
    async with FakeLiveGateway() as server:
        calls = 0

        async def resolver() -> str:
            nonlocal calls
            calls += 1
            return server.ws_url

        async with make(server, gateway=None, gateway_resolver=resolver) as live:
            await live.wait_connected(3)
            await server.drop_connections()
            await eventually(lambda: calls == 2)
            await live.wait_connected(3)
            assert live.gateway == server.ws_url


async def test_gateway_lookup_through_the_rest_api():
    gateway = {"host": "gw.example", "port": 8443, "pathPrefix": "/lcg/", "country": "DE"}
    lookups: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        lookups.append(request)
        return httpx2.Response(200, json=gateway)

    client = OpenShockClient(TOKEN, httpx_args={"transport": httpx2.MockTransport(handler)})
    live = LiveControlClient(HUB, client=client)
    resolved = await live._resolve_gateway()
    assert isinstance(resolved, LcgResponseV2)
    assert lookups[0].url.path == f"/2/devices/{HUB}/lcg"
    assert live._url_for(resolved) == f"wss://gw.example:8443/lcg/1/ws/live/{HUB}"
    assert live._headers["OpenShockToken"] == TOKEN
    await client.get_async_httpx_client().aclose()


async def test_hub_offline_at_lookup_is_retried():
    async with FakeLiveGateway() as server:
        answers = iter([404, 404, 200])

        def handler(request: httpx2.Request) -> httpx2.Response:
            if next(answers) == 404:
                return httpx2.Response(
                    404, json={"type": "Device.NotOnline", "title": "Hub is not online", "status": 404}
                )
            return httpx2.Response(200, json={"host": "unused", "port": 443, "pathPrefix": "", "country": "DE"})

        client = OpenShockClient(TOKEN, httpx_args={"transport": httpx2.MockTransport(handler)})
        live = LiveControlClient(HUB, client=client, retry_policy=FAST)
        # Point the socket at the fake while keeping the real REST lookup in the loop.
        live._url_for = lambda gateway: f"{server.ws_url}/1/ws/live/{HUB}"  # type: ignore[method-assign]
        async with live:
            await live.wait_connected(3)
        await client.get_async_httpx_client().aclose()


def test_argument_validation():
    with pytest.raises(ValueError, match="not both"):
        LiveControlClient(HUB, api_token="a", client=OpenShockClient("b"))
    with pytest.raises(ValueError, match="tps"):
        LiveControlClient(HUB, api_token="a", tps=50)
    with pytest.raises(ValueError):
        LiveControlClient(HUB)
    with pytest.raises(ValueError):
        LiveControlClient(HUB, headers={"Cookie": "openShockSession=abc"})
    assert (
        LiveControlClient(UUID(HUB), api_token="a", gateway="gw.example")
        ._url_for("gw.example")
        .startswith("wss://gw.example/1/ws/live/")
    )


async def test_intake_frame_validates():
    live = LiveControlClient(HUB, api_token="a", gateway="gw.example")
    with pytest.raises(ValueError):
        live.intake_frame(SHOCKER, ControlType.SHOCK, 101)
    with pytest.raises(ValueError):
        live.intake_frame(SHOCKER, "Zap", 10)


@pytest.mark.parametrize("hold_for", [float("nan"), float("inf"), -1.0])
async def test_hold_for_must_be_finite(hold_for):
    live = LiveControlClient(HUB, api_token=TOKEN, gateway="ws://127.0.0.1:1")
    with pytest.raises(ValueError, match="hold_for"):
        live.intake_frame(SHOCKER, ControlType.VIBRATE, 10, hold_for=hold_for)


async def test_unknown_control_type_is_rejected_everywhere():
    live = LiveControlClient(HUB, api_token=TOKEN, gateway="ws://127.0.0.1:1")
    with pytest.raises(ValueError, match="Zap"):
        live.intake_frame(SHOCKER, "Zap", 10)
    with pytest.raises(ValueError, match="Zap"):
        await live.send_frame(SHOCKER, "Zap", 10)
