"""
Minimal SignalR client: JSON hub protocol over WebSockets with negotiation skipped.

Covers what the OpenShock hubs need: server-to-client invocations, client-to-server
invocations with and without completion, keep-alive pings and the close message.
Streaming and the MessagePack protocol are not implemented.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from collections.abc import Callable, Mapping
from typing import Any

from websockets.asyncio.client import ClientConnection

from ..exceptions import HubInvocationError, OpenShockConnectionError
from ._events import Event
from ._transport import RetryPolicy, WebSocketSession, _ServerClose

RECORD_SEPARATOR = "\x1e"

_INVOCATION = 1
_STREAM_ITEM = 2
_COMPLETION = 3
_PING = 6
_CLOSE = 7

#: How often we ping. The server drops clients it has not heard from for 30 seconds.
KEEP_ALIVE_INTERVAL = 15.0
HANDSHAKE_TIMEOUT = 15.0


def encode(message: Mapping[str, Any]) -> str:
    return json.dumps(message, separators=(",", ":")) + RECORD_SEPARATOR


def decode(data: str) -> list[dict[str, Any]]:
    return [json.loads(part) for part in data.split(RECORD_SEPARATOR) if part]


class SignalRConnection(WebSocketSession):
    _name = "signalr"

    def __init__(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        user_agent: str,
        retry_policy: RetryPolicy,
        logger: logging.Logger | None = None,
    ) -> None:
        super().__init__(retry_policy=retry_policy, logger=logger)
        self._url = url
        self._headers = dict(headers)
        self._user_agent = user_agent
        self._targets: dict[str, Callable[[list[Any]], None]] = {}
        self._raw_events: dict[str, Event[...]] = {}
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._ids = itertools.count(1)
        self._keep_alive: asyncio.Task[None] | None = None
        self._backlog: list[dict[str, Any]] = []

    # --- public API --------------------------------------------------------

    def on(self, target: str, handler: Callable[..., object] | None = None) -> Any:
        """
        Subscribe to a server-to-client method by name. The handler receives the
        invocation's arguments positionally, as decoded JSON.

        Use this for hub methods this SDK version has no typed event for. Works as a
        decorator (``@hub.on("Method")``) or as a plain call returning an unsubscribe
        function (``hub.on("Method", handler)``).
        """
        event = self._raw_events.setdefault(target.lower(), Event(target))
        if handler is None:
            return event
        return event.subscribe(handler)

    async def send(self, target: str, *args: Any) -> None:
        """Invoke a hub method without waiting for the server to finish it."""
        await self._send_text(encode({"type": _INVOCATION, "target": target, "arguments": list(args)}))

    async def invoke(self, target: str, *args: Any, timeout: float | None = 30.0) -> Any:
        """
        Invoke a hub method and wait for its completion. Returns the method's result.

        Raises :class:`~openshock.exceptions.HubInvocationError` if the hub reports an
        error and :class:`~openshock.exceptions.OpenShockConnectionError` if the
        connection is lost before the completion arrives.
        """
        invocation_id = str(next(self._ids))
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[invocation_id] = future
        try:
            await self._send_text(
                encode({"type": _INVOCATION, "invocationId": invocation_id, "target": target, "arguments": list(args)})
            )
            return await asyncio.wait_for(future, timeout)
        finally:
            self._pending.pop(invocation_id, None)

    # --- session hooks -----------------------------------------------------

    def _register(self, target: str, callback: Callable[[list[Any]], None]) -> None:
        """Internal typed handler for a server-to-client method."""
        self._targets[target.lower()] = callback

    async def _open(self) -> ClientConnection:
        ws = await self._connect(self._url, self._headers, self._user_agent)
        try:
            await ws.send(encode({"protocol": "json", "version": 1}))
            raw = await asyncio.wait_for(ws.recv(), HANDSHAKE_TIMEOUT)
            text = raw if isinstance(raw, str) else raw.decode("utf-8")
            messages = decode(text)
            if not messages:
                raise OpenShockConnectionError("Empty SignalR handshake response")
            error = messages[0].get("error")
            if error:
                raise OpenShockConnectionError(f"SignalR handshake failed: {error}")
            # Anything after the handshake response in the same frame is regular traffic.
            self._backlog = messages[1:]
            return ws
        except BaseException:
            await self._close_ws(ws)
            raise

    async def _after_open(self) -> None:
        self._keep_alive = asyncio.create_task(self._keep_alive_loop(), name="openshock-signalr-keepalive")
        backlog, self._backlog = self._backlog, []
        for message in backlog:
            self._handle_message(message)

    async def _after_close(self, error: BaseException | None) -> None:
        task, self._keep_alive = self._keep_alive, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        for future in self._pending.values():
            if not future.done():
                future.set_exception(OpenShockConnectionError("The connection was lost before the hub answered"))
        self._pending.clear()

    async def _handle(self, message: str) -> None:
        for decoded in decode(message):
            self._handle_message(decoded)

    # --- internals ---------------------------------------------------------

    def _handle_message(self, message: dict[str, Any]) -> None:
        kind = message.get("type")
        if kind == _INVOCATION:
            target = str(message.get("target", ""))
            arguments = list(message.get("arguments") or [])
            callback = self._targets.get(target.lower())
            if callback is not None:
                try:
                    callback(arguments)
                except Exception:
                    self._log.exception("Could not parse arguments of %s: %.200r", target, arguments)
            raw = self._raw_events.get(target.lower())
            if raw is not None:
                self._emit(raw.emit, *arguments)
            if callback is None and raw is None:
                self._log.debug("No handler for hub method %s", target)
        elif kind == _COMPLETION:
            future = self._pending.get(str(message.get("invocationId")))
            if future is None or future.done():
                return
            if message.get("error"):
                future.set_exception(HubInvocationError(str(message["error"])))
            else:
                future.set_result(message.get("result"))
        elif kind == _CLOSE:
            raise _ServerClose(message.get("error"), bool(message.get("allowReconnect", False)))
        elif kind in (_PING, _STREAM_ITEM):
            return
        else:
            self._log.debug("Ignoring SignalR message of type %r", kind)

    async def _keep_alive_loop(self) -> None:
        ping = encode({"type": _PING})
        while True:
            await asyncio.sleep(KEEP_ALIVE_INTERVAL)
            try:
                await self._send_text(ping)
            except OpenShockConnectionError:
                return
