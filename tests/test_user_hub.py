"""UserHubClient against a fake SignalR hub: handshake, events, invocations, reconnects."""

import asyncio
from uuid import UUID

import pytest

from openshock import HubInvocationError, OpenShockAuthError, OpenShockConnectionError
from openshock.realtime import ConnectionState, HubUpdateType, OtaUpdateProgressTask, StepRetryPolicy, UserHubClient
from openshock.rest.models import Control, ControlType

from .fakes import TOKEN, FakeSignalRHub, eventually

HUB = "11111111-1111-1111-1111-111111111111"
SHOCKER = "22222222-2222-2222-2222-222222222222"
USER = "33333333-3333-3333-3333-333333333333"

FAST = StepRetryPolicy((0, 0.01))


def make(server: FakeSignalRHub, token: str = TOKEN, **kwargs) -> UserHubClient:
    kwargs.setdefault("retry_policy", FAST)
    return UserHubClient(token, base_url=server.http_url, **kwargs)


async def test_connects_and_receives_welcome():
    async with FakeSignalRHub() as server:
        hub = make(server, app_name="Tests", app_version="1.0")
        welcomes: list[str] = []
        connected: list[bool] = []
        hub.on_welcome(welcomes.append)
        hub.on_connected(lambda: connected.append(True))

        async with hub:
            assert hub.state is ConnectionState.CONNECTED
            await eventually(lambda: welcomes)
            assert hub.connection_id == welcomes[0] == "conn-1"
            assert connected == [True]

            request = server.requests[0]
            assert request.path == "/1/hubs/user"
            assert request.headers["User-Agent"].startswith("OpenShock.SDK.Python.Hub/")
            assert "Tests 1.0" in request.headers["User-Agent"]

        assert hub.state is ConnectionState.DISCONNECTED


async def test_typed_events():
    async with FakeSignalRHub() as server:
        hub = make(server)
        got: dict[str, tuple] = {}
        hub.on_hub_status(lambda states: got.__setitem__("status", (states,)))
        hub.on_hub_update(lambda hub_id, kind: got.__setitem__("update", (hub_id, kind)))
        hub.on_ota_install_progress(lambda *args: got.__setitem__("ota", args))

        @hub.on_log
        async def on_log(sender, logs):
            got["log"] = (sender, logs)

        async with hub:
            await server.push("DeviceStatus", [{"device": HUB, "online": True, "firmwareVersion": "1.4.0"}])
            await server.push(
                "Log",
                {
                    "id": USER,
                    "name": "Someone",
                    "image": "https://img",
                    "customName": "Bot",
                    "connectionId": "abc",
                    "additionalItems": {"k": "v"},
                },
                [
                    {
                        "shocker": {"id": SHOCKER, "name": "Leg"},
                        "type": 2,
                        "intensity": 30,
                        "duration": 1000,
                        "executedAt": "2024-06-01T12:00:00.1234567Z",
                        "liveControl": True,
                    }
                ],
            )
            await server.push("DeviceUpdate", HUB, 2)
            await server.push("OtaInstallProgress", HUB, 7, 4, 0.5)
            await eventually(lambda: len(got) == 4)

        (states,) = got["status"]
        assert states[0].device == UUID(HUB) and states[0].online and states[0].firmware_version == "1.4.0"

        sender, logs = got["log"]
        assert sender.custom_name == "Bot" and sender.connection_id == "abc" and sender.additional_items == {"k": "v"}
        assert logs[0].type is ControlType.VIBRATE
        assert logs[0].shocker.name == "Leg" and logs[0].live_control

        assert got["update"] == (UUID(HUB), HubUpdateType.SHOCKER_UPDATED)
        assert got["ota"] == (UUID(HUB), 7, OtaUpdateProgressTask.FLASHING_APPLICATION, 0.5)


async def test_raw_events_for_unknown_methods():
    async with FakeSignalRHub() as server:
        hub = make(server)
        seen: list[tuple] = []
        unsubscribe = hub.on("BrandNewEvent", lambda *args: seen.append(args))
        async with hub:
            await server.push("BrandNewEvent", 1, "two")
            await eventually(lambda: seen)
            unsubscribe()
            await server.push("BrandNewEvent", 3)
            await server.push("DeviceUpdate", HUB, 0)
            await asyncio.sleep(0.05)
        assert seen == [(1, "two")]


async def test_control_sends_integers_and_waits_for_completion():
    async with FakeSignalRHub() as server:
        async with make(server) as hub:
            await hub.control(
                [Control(id=UUID(SHOCKER), type_=ControlType.SHOCK, intensity=10, duration=300, exclusive=True)],
                custom_name="Bot",
            )
            await hub.reboot(HUB)

        control, reboot = server.invocations
        assert control["target"] == "ControlV2"
        assert control["arguments"] == [
            [{"id": SHOCKER, "type": 1, "intensity": 10, "duration": 300, "exclusive": True}],
            "Bot",
        ]
        assert reboot["target"] == "Reboot" and reboot["arguments"] == [HUB]


async def test_hub_error_is_raised():
    async with FakeSignalRHub() as server:
        server.fail_targets.add("EmergencyStop")
        async with make(server) as hub:
            with pytest.raises(HubInvocationError, match="EmergencyStop failed"):
                await hub.emergency_stop(HUB)


async def test_bad_token_fails_start():
    async with FakeSignalRHub() as server:
        hub = make(server, token="wrong")
        with pytest.raises(OpenShockAuthError):
            await hub.start()
        assert hub.state is ConnectionState.DISCONNECTED


async def test_handshake_error_fails_start():
    async with FakeSignalRHub() as server:
        server.handshake_error = "Unsupported protocol"
        with pytest.raises(OpenShockConnectionError, match="Unsupported protocol"):
            await make(server).start()


async def test_unreachable_server_fails_start():
    hub = UserHubClient(TOKEN, base_url="http://127.0.0.1:1")
    with pytest.raises(OpenShockConnectionError):
        await hub.start()


async def test_reconnects_after_connection_loss():
    async with FakeSignalRHub() as server:
        hub = make(server)
        events: list[str] = []
        hub.on_connected(lambda: events.append("connected"))
        hub.on_reconnecting(lambda error: events.append("reconnecting"))
        hub.on_reconnected(lambda: events.append("reconnected"))
        hub.on_closed(lambda error: events.append(f"closed:{error}"))

        async with hub:
            await eventually(lambda: hub.connection_id == "conn-1")
            await server.drop_connections()
            await eventually(lambda: "reconnected" in events)
            await eventually(lambda: hub.connection_id == "conn-2")
            assert hub.state is ConnectionState.CONNECTED
            # The new connection is fully usable.
            await hub.control(Control(id=UUID(SHOCKER), type_=ControlType.VIBRATE, intensity=1, duration=300))

        assert events == ["connected", "reconnecting", "reconnected", "closed:None"]


async def test_pending_invocation_fails_when_connection_drops():
    async with FakeSignalRHub() as server, make(server) as hub:
        original = server._on_message

        async def swallow(connection, message):
            if message.get("target") == "Reboot":
                await server.drop_connections()
                return
            await original(connection, message)

        server._on_message = swallow  # type: ignore[method-assign]
        with pytest.raises(OpenShockConnectionError):
            await hub.reboot(HUB)


async def test_revoked_token_ends_the_session():
    async with FakeSignalRHub() as server:
        hub = make(server)
        closed: list[BaseException | None] = []
        hub.on_closed(closed.append)
        await hub.start()
        hub._headers["OpenShockToken"] = "revoked"  # the next reconnect is refused
        await server.drop_connections()
        with pytest.raises(OpenShockAuthError):
            await asyncio.wait_for(hub.wait_closed(), 3)
        await eventually(lambda: closed)
        assert isinstance(closed[0], OpenShockAuthError)
        assert hub.state is ConnectionState.DISCONNECTED
        await hub.stop()


async def test_server_close_without_reconnect_ends_the_session():
    async with FakeSignalRHub() as server:
        hub = make(server)
        await hub.start()
        await server.send_close("Server shutting down", allow_reconnect=False)
        with pytest.raises(OpenShockConnectionError, match="Server shutting down"):
            await asyncio.wait_for(hub.wait_closed(), 3)
        await hub.stop()


async def test_server_close_with_reconnect_reconnects():
    async with FakeSignalRHub() as server, make(server) as hub:
        await eventually(lambda: hub.connection_id == "conn-1")
        await server.send_close(None, allow_reconnect=True)
        await eventually(lambda: hub.connection_id == "conn-2")


async def test_close_in_the_handshake_frame_reconnects_when_allowed():
    async with FakeSignalRHub() as server:
        server.close_with_handshake = [True]
        async with make(server) as hub:
            await eventually(lambda: hub.connection_id == "conn-2")
            assert hub.is_connected


async def test_close_in_the_handshake_frame_ends_the_session_when_not_allowed():
    async with FakeSignalRHub() as server:
        server.close_with_handshake = [False]
        hub = make(server)
        await hub.start()
        with pytest.raises(OpenShockConnectionError, match="Draining"):
            await asyncio.wait_for(hub.wait_closed(), 3)
        await hub.stop()


async def test_concurrent_start_is_refused():
    async with FakeSignalRHub() as server:
        server.handshake_delay = 0.2
        hub = make(server)
        first = asyncio.create_task(hub.start())
        await eventually(lambda: hub.state is ConnectionState.CONNECTING)
        with pytest.raises(RuntimeError, match="already started"):
            await hub.start()
        await first
        assert len(server.requests) == 1
        await hub.stop()


async def test_stop_during_start_aborts_the_connection():
    async with FakeSignalRHub() as server:
        server.handshake_delay = 0.5
        hub = make(server)
        starting = asyncio.create_task(hub.start())
        await eventually(lambda: hub.state is ConnectionState.CONNECTING)
        await hub.stop()
        with pytest.raises(OpenShockConnectionError, match="stop"):
            await starting
        assert hub.state is ConnectionState.DISCONNECTED
        await asyncio.sleep(0.6)
        assert not hub.is_connected and not server.connections
        # The client is reusable afterwards.
        server.handshake_delay = 0
        async with hub:
            assert hub.is_connected


async def test_stop_does_not_wait_forever_for_a_stuck_handler():
    async with FakeSignalRHub() as server:
        hub = make(server)
        hub._drain_timeout = 0.1
        entered = asyncio.Event()

        @hub.on_welcome
        async def stuck(_connection_id: str) -> None:
            entered.set()
            await asyncio.Event().wait()

        await hub.start()
        await asyncio.wait_for(entered.wait(), 3)
        await asyncio.wait_for(hub.stop(), 2)
        assert hub.state is ConnectionState.DISCONNECTED


async def test_restart_does_not_share_events_with_a_leftover_dispatcher():
    async with FakeSignalRHub() as server:
        hub = make(server)
        release = asyncio.Event()
        welcomes: list[str] = []

        @hub.on_welcome
        async def slow_first(connection_id: str) -> None:
            welcomes.append(connection_id)
            if connection_id == "conn-1":
                await release.wait()

        await hub.start()
        await eventually(lambda: welcomes == ["conn-1"])
        old_dispatcher = hub._dispatcher
        assert old_dispatcher is not None
        # The session ends on its own while the first handler is still running.
        await server.send_close("bye", allow_reconnect=False)
        await eventually(lambda: hub.state is ConnectionState.DISCONNECTED)

        await hub.start()
        await eventually(lambda: welcomes == ["conn-1", "conn-2"])
        release.set()
        # The old dispatcher finishes with its own queue and exits instead of lingering.
        await asyncio.wait_for(old_dispatcher, 3)
        await server.push("DeviceUpdate", HUB, 0)
        await hub.stop()
        assert welcomes == ["conn-1", "conn-2"]


async def test_handler_may_stop_the_client():
    async with FakeSignalRHub() as server:
        hub = make(server)

        @hub.on_welcome
        async def stop_on_welcome(_connection_id: str) -> None:
            await hub.stop()

        await hub.start()
        await asyncio.wait_for(hub.wait_closed(), 3)
        assert hub.state is ConnectionState.DISCONNECTED


async def test_failing_handler_does_not_break_the_connection():
    async with FakeSignalRHub() as server:
        hub = make(server)
        seen: list[UUID] = []

        def boom(hub_id: UUID, kind: HubUpdateType) -> None:
            raise RuntimeError("handler bug")

        hub.on_hub_update(boom)
        hub.on_hub_update(lambda hub_id, kind: seen.append(hub_id))
        async with hub:
            await server.push("DeviceUpdate", HUB, 0)
            await server.push("DeviceUpdate", "not-a-uuid", 0)  # unparseable: logged and skipped
            await server.push("DeviceUpdate", HUB, 1)
            await eventually(lambda: len(seen) == 2)
            assert hub.is_connected


async def test_requires_credentials():
    with pytest.raises(ValueError):
        UserHubClient()
    UserHubClient(headers={"Cookie": "openShockSession=abc"})


async def test_unparseable_rejection_is_still_reported_as_auth_error():
    """Production sits behind a proxy whose 401 to an upgrade request has a truncated chunked body."""

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        request = (await reader.readuntil(b"\r\n\r\n")).decode().lower()
        if "upgrade: websocket" in request:
            writer.write(b"HTTP/1.1 401 Unauthorized\r\nTransfer-Encoding: chunked\r\n\r\n")
        else:
            body = b'{"type":"Authentication.CookieMissingOrInvalid","title":"Unauthorized","status":401}'
            writer.write(
                b"HTTP/1.1 401 Unauthorized\r\nContent-Type: application/problem+json\r\n"
                b"Connection: close\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
            )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        with pytest.raises(OpenShockAuthError) as info:
            await UserHubClient("bad", base_url=f"http://127.0.0.1:{port}").start()
        assert info.value.problem_type == "Authentication.CookieMissingOrInvalid"
    finally:
        server.close()
        await server.wait_closed()
