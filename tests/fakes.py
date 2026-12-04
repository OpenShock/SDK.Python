"""In-process fakes of the OpenShock SignalR user hub and live control gateway."""

from __future__ import annotations

import asyncio
import http
import json
from typing import Any

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

RS = "\x1e"
TOKEN = "good-token"


def _problem(connection: ServerConnection, status: int, type_: str) -> Any:
    response = connection.respond(
        http.HTTPStatus(status), json.dumps({"type": type_, "title": type_, "status": status})
    )
    response.headers["Content-Type"] = "application/problem+json"
    return response


class _FakeServer:
    def __init__(self) -> None:
        self.connections: list[ServerConnection] = []
        self.requests: list[Any] = []
        self.connected = asyncio.Event()
        self._server: Any = None

    async def __aenter__(self):
        self._server = await serve(self._handler, "127.0.0.1", 0, process_request=self._process_request)
        return self

    async def __aexit__(self, *exc: object) -> None:
        self._server.close()
        await self._server.wait_closed()

    @property
    def port(self) -> int:
        return int(next(iter(self._server.sockets)).getsockname()[1])

    def _process_request(self, connection: ServerConnection, request: Any) -> Any:
        self.requests.append(request)
        if request.headers.get("OpenShockToken") != TOKEN:
            return connection.respond(http.HTTPStatus.UNAUTHORIZED, "")
        return None

    async def _handler(self, connection: ServerConnection) -> None:
        raise NotImplementedError

    async def drop_connections(self) -> None:
        """Abruptly close every open connection, as a network failure would."""
        self.connected.clear()
        for connection in list(self.connections):
            await connection.close(code=1011)


class FakeSignalRHub(_FakeServer):
    """Speaks the SignalR JSON protocol. Records invocations and can push events."""

    def __init__(self) -> None:
        super().__init__()
        self.invocations: list[dict[str, Any]] = []
        self.pings = 0
        self.fail_targets: set[str] = set()
        self.handshake_error: str | None = None
        #: Close messages to append to the handshake frame of the next connections.
        self.close_with_handshake: list[bool] = []
        #: Seconds to wait before answering the handshake.
        self.handshake_delay = 0.0

    @property
    def http_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    async def push(self, target: str, *arguments: Any) -> None:
        message = json.dumps({"type": 1, "target": target, "arguments": list(arguments)}) + RS
        for connection in list(self.connections):
            await connection.send(message)

    async def send_close(self, error: str | None = None, allow_reconnect: bool = False) -> None:
        message = json.dumps({"type": 7, "error": error, "allowReconnect": allow_reconnect}) + RS
        for connection in list(self.connections):
            await connection.send(message)

    async def _handler(self, connection: ServerConnection) -> None:
        try:
            handshake = json.loads(str(await connection.recv()).rstrip(RS))
            assert handshake == {"protocol": "json", "version": 1}
            if self.handshake_error:
                await connection.send(json.dumps({"error": self.handshake_error}) + RS)
                return
            if self.handshake_delay:
                await asyncio.sleep(self.handshake_delay)
            if self.close_with_handshake:
                allow = self.close_with_handshake.pop(0)
                close = json.dumps({"type": 7, "error": "Draining", "allowReconnect": allow})
                await connection.send("{}" + RS + close + RS)
                return
            index = len(self.requests)
            # The real server may put the first invocation in the same frame as the handshake response.
            welcome = json.dumps({"type": 1, "target": "Welcome", "arguments": [f"conn-{index}"]})
            await connection.send("{}" + RS + welcome + RS)
            self.connections.append(connection)
            self.connected.set()
            async for raw in connection:
                for part in str(raw).split(RS):
                    if part:
                        await self._on_message(connection, json.loads(part))
        except ConnectionClosed:
            pass
        finally:
            if connection in self.connections:
                self.connections.remove(connection)

    async def _on_message(self, connection: ServerConnection, message: dict[str, Any]) -> None:
        if message["type"] == 6:
            self.pings += 1
            return
        if message["type"] != 1:
            return
        self.invocations.append(message)
        invocation_id = message.get("invocationId")
        if invocation_id is None:
            return
        completion: dict[str, Any] = {"type": 3, "invocationId": invocation_id}
        if message["target"] in self.fail_targets:
            completion["error"] = f"{message['target']} failed"
        await connection.send(json.dumps(completion) + RS)


class FakeLiveGateway(_FakeServer):
    """Speaks the live control protocol, answering in PascalCase like the real gateway."""

    def __init__(self, *, tps: int = 10) -> None:
        super().__init__()
        self.tps = tps
        self.received: list[dict[str, Any]] = []
        #: Problem types to answer the next connection attempts with, instead of accepting.
        self.reject_with: list[tuple[int, str]] = []

    @property
    def ws_url(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    def frames(self) -> list[list[dict[str, Any]]]:
        return [m["data"] for m in self.received if m["requestType"] == "BulkFrame"]

    def _process_request(self, connection: ServerConnection, request: Any) -> Any:
        rejected = super()._process_request(connection, request)
        if rejected is not None:
            return rejected
        if self.reject_with:
            status, type_ = self.reject_with.pop(0)
            return _problem(connection, status, type_)
        return None

    async def send(self, response_type: str, data: Any = None) -> None:
        message = json.dumps({"ResponseType": response_type, "Data": data})
        for connection in list(self.connections):
            await connection.send(message)

    async def _handler(self, connection: ServerConnection) -> None:
        self.connections.append(connection)
        try:
            await connection.send(json.dumps({"ResponseType": "TPS", "Data": {"Client": self.tps}}))
            await connection.send(json.dumps({"ResponseType": "DeviceConnected", "Data": None}))
            self.connected.set()
            async for raw in connection:
                message = json.loads(raw)
                # The real gateway force-closes on a request without data.
                if message.get("data") is None:
                    await connection.close(code=1007, reason="Invalid json message received")
                    return
                self.received.append(message)
                if message["requestType"] == "Pong":
                    await connection.send(
                        json.dumps({"ResponseType": "LatencyAnnounce", "Data": {"DeviceLatency": 3, "OwnLatency": 12}})
                    )
        except ConnectionClosed:
            pass
        finally:
            if connection in self.connections:
                self.connections.remove(connection)


async def eventually(predicate: Any, timeout: float = 3.0) -> None:
    """Wait until ``predicate()`` is truthy."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition was not met in time")
        await asyncio.sleep(0.01)
