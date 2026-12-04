"""A WebSocket session that keeps itself connected. Shared by the realtime clients."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from enum import StrEnum
from types import TracebackType
from typing import Any, Protocol, TypeVar

import httpx2
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidMessage, InvalidStatus

from ..exceptions import (
    HubNotFound,
    OpenShockApiError,
    OpenShockAuthError,
    OpenShockConnectionError,
    OpenShockNotFound,
    error_from_response,
)
from ._events import Event

_SelfT = TypeVar("_SelfT", bound="WebSocketSession")


class ConnectionState(StrEnum):
    DISCONNECTED = "Disconnected"
    CONNECTING = "Connecting"
    CONNECTED = "Connected"
    RECONNECTING = "Reconnecting"

    def __str__(self) -> str:
        return str(self.value)


class RetryPolicy(Protocol):
    """Decides how long to wait before a reconnect attempt."""

    def next_delay(self, attempt: int) -> float | None:
        """
        ``attempt`` is the number of consecutive failed attempts so far (0 for the first
        retry after a connection loss). Return the delay in seconds, or ``None`` to give up.
        """
        ...


class StepRetryPolicy:
    """
    Walks through ``steps`` (seconds) and then keeps using the last one forever,
    or gives up after ``max_attempts`` consecutive failures if that is set.
    """

    def __init__(self, steps: Sequence[float], *, max_attempts: int | None = None) -> None:
        if not steps:
            raise ValueError("steps must not be empty")
        self.steps = tuple(steps)
        self.max_attempts = max_attempts

    def next_delay(self, attempt: int) -> float | None:
        if self.max_attempts is not None and attempt >= self.max_attempts:
            return None
        return self.steps[min(attempt, len(self.steps) - 1)]


class _ServerClose(Exception):
    """The server asked us to close the connection at protocol level."""

    def __init__(self, error: str | None, allow_reconnect: bool) -> None:
        super().__init__(error or "Connection closed by server")
        self.error = error
        self.allow_reconnect = allow_reconnect


_SENTINEL: Any = object()


def _rejection(status_code: int, text: str, url: str) -> OpenShockApiError:
    try:
        body_json: Any = json.loads(text) if text else None
    except ValueError:
        body_json = None
    return error_from_response(status_code=status_code, body_text=text, body_json=body_json, method="GET", url=url)


async def _probe_rejection(url: str, headers: Mapping[str, str], user_agent: str) -> OpenShockApiError | None:
    """
    Repeat a failed WebSocket upgrade as a plain GET to learn why it was refused.
    Returns an error only for answers that are meaningful without the upgrade.
    """
    http_url = "http" + url[2:] if url.startswith(("ws://", "wss://")) else url
    try:
        async with httpx2.AsyncClient(timeout=10) as client:
            resp = await client.get(http_url, headers={**headers, "User-Agent": user_agent})
    except httpx2.HTTPError:
        return None
    error = _rejection(resp.status_code, resp.text, url)
    if resp.status_code in (401, 403) or type(error) not in (OpenShockApiError, OpenShockNotFound):
        return error
    return None


class WebSocketSession:
    """
    Base class of the realtime clients: owns the socket, the receive loop, reconnection
    and ordered event dispatch. Not meant to be used directly.

    Lifecycle events (available on every realtime client):

    - ``on_connected()`` — the first connection was established
    - ``on_reconnecting(error)`` — the connection was lost, reconnecting
    - ``on_reconnected()`` — a reconnect succeeded
    - ``on_closed(error)`` — the session ended; ``error`` is ``None`` after :meth:`stop`
    """

    #: Keep retrying when the very first connection attempt fails with a non-fatal error.
    _retry_initial = False
    _name = "websocket"
    #: How long stop() lets event handlers finish before cancelling them, in seconds.
    _drain_timeout = 5.0

    def __init__(self, *, retry_policy: RetryPolicy, logger: logging.Logger | None = None) -> None:
        self._retry_policy = retry_policy
        self._log = logger or logging.getLogger(f"openshock.realtime.{self._name}")

        self.on_connected: Event[[]] = Event("on_connected")
        self.on_reconnecting: Event[[BaseException | None]] = Event("on_reconnecting")
        self.on_reconnected: Event[[]] = Event("on_reconnected")
        self.on_closed: Event[[BaseException | None]] = Event("on_closed")

        self._state = ConnectionState.DISCONNECTED
        self._ws: ClientConnection | None = None
        self._runner: asyncio.Task[None] | None = None
        self._dispatcher: asyncio.Task[None] | None = None
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        self._connected = asyncio.Event()
        self._closed = asyncio.Event()
        self._closed.set()
        self._close_error: BaseException | None = None
        self._finalized = True
        self._starting = False
        self._abort_start = False
        self._startup: asyncio.Future[ClientConnection] | None = None

    # --- public API --------------------------------------------------------

    @property
    def state(self) -> ConnectionState:
        return self._state

    @property
    def is_connected(self) -> bool:
        return self._state is ConnectionState.CONNECTED

    async def start(self) -> None:
        """
        Open the connection and start processing messages in the background.

        Raises :class:`~openshock.exceptions.OpenShockAuthError` (or another
        :class:`~openshock.exceptions.OpenShockError`) if the connection is refused.
        """
        if self._starting or (self._runner is not None and not self._runner.done()):
            raise RuntimeError(f"{type(self).__name__} is already started")

        # Claim the session before the first await, so a concurrent start() is refused and
        # stop() knows there is a connection attempt to abort.
        self._starting = True
        self._abort_start = False
        try:
            self._closed.clear()
            self._close_error = None
            self._state = ConnectionState.CONNECTING

            ws: ClientConnection | None = None
            error: BaseException | None = None
            self._startup = asyncio.ensure_future(self._open())
            try:
                ws = await self._startup
            except asyncio.CancelledError:
                self._startup.cancel()
                self._abandon_start()
                if self._abort_start:
                    raise OpenShockConnectionError("stop() was called while connecting") from None
                raise
            except Exception as exc:
                if self._abort_start or not self._retry_initial or self._is_fatal(exc):
                    self._abandon_start()
                    if isinstance(exc, OpenShockApiError | OpenShockConnectionError):
                        raise
                    raise OpenShockConnectionError(f"Could not connect: {exc}") from exc
                self._log.info("Initial connection failed (%s), retrying in the background", exc)
                error = exc

            if self._abort_start:
                # stop() ran after the connection attempt finished but before we resumed.
                if ws is not None:
                    await self._close_ws(ws)
                self._abandon_start()
                raise OpenShockConnectionError("stop() was called while connecting")

            # No awaits from here on: the session becomes visible to stop() in one step.
            # Each dispatcher owns its queue, so one left over from an earlier session
            # (still inside a slow handler) can never consume this session's events.
            self._queue = asyncio.Queue()
            self._finalized = False
            if ws is not None:
                # Be usable as soon as start() returns, before the background task first runs.
                self._mark_connected(ws)
            self._dispatcher = asyncio.create_task(
                self._dispatch_loop(self._queue), name=f"openshock-{self._name}-dispatch"
            )
            self._runner = asyncio.create_task(self._run(ws, error), name=f"openshock-{self._name}")
        finally:
            self._starting = False
            self._startup = None

    def _abandon_start(self) -> None:
        self._state = ConnectionState.DISCONNECTED
        self._closed.set()

    async def stop(self) -> None:
        """Close the connection and stop reconnecting. Safe to call more than once."""
        if self._starting:
            # start() is still connecting: abort it. It raises in the task that called it.
            self._abort_start = True
            startup = self._startup
            if startup is not None and not startup.done():
                startup.cancel()
                await asyncio.gather(startup, return_exceptions=True)
        runner, self._runner = self._runner, None
        if runner is not None:
            runner.cancel()
            await asyncio.gather(runner, return_exceptions=True)
            # A task cancelled before it first ran never reaches its own cleanup.
            await self._finalize(None)
        dispatcher, self._dispatcher = self._dispatcher, None
        if dispatcher is not None and dispatcher is not asyncio.current_task():
            # Let queued events (including on_closed) be delivered, but do not let a handler
            # that never returns keep stop() from returning.
            await asyncio.wait({dispatcher}, timeout=self._drain_timeout)
            if not dispatcher.done():
                self._log.warning("An event handler did not finish within %ss, cancelling it", self._drain_timeout)
                dispatcher.cancel()
            await asyncio.gather(dispatcher, return_exceptions=True)

    async def wait_connected(self, timeout: float | None = None) -> None:
        """Wait until the connection is established. Raises if the session closes first."""
        connected = asyncio.ensure_future(self._connected.wait())
        closed = asyncio.ensure_future(self._closed.wait())
        try:
            done, _ = await asyncio.wait({connected, closed}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
        finally:
            connected.cancel()
            closed.cancel()
        if self._connected.is_set():
            return
        if not done:
            raise TimeoutError()
        raise self._close_error or OpenShockConnectionError("The connection was closed")

    async def wait_closed(self) -> None:
        """
        Block until the session ends. Returns normally after :meth:`stop`; raises the
        error if the session ended because of one (e.g. the token was revoked).
        """
        await self._closed.wait()
        if self._close_error is not None:
            raise self._close_error

    async def __aenter__(self: _SelfT) -> _SelfT:
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.stop()

    # --- hooks for subclasses ----------------------------------------------

    async def _open(self) -> ClientConnection:
        """Establish one connection, including any protocol handshake."""
        raise NotImplementedError

    async def _handle(self, message: str) -> None:
        """Process one incoming text message."""
        raise NotImplementedError

    async def _after_open(self) -> None:
        """Called once a connection is established, before messages are pumped."""

    async def _after_close(self, error: BaseException | None) -> None:
        """Called after a connection ended, before any reconnect."""

    def _is_fatal(self, exc: BaseException) -> bool:
        """Errors for which retrying is pointless."""
        return isinstance(exc, OpenShockAuthError | HubNotFound)

    # --- helpers for subclasses --------------------------------------------

    async def _connect(self, url: str, headers: Mapping[str, str], user_agent: str) -> ClientConnection:
        """Open the socket, translating an HTTP rejection into an ``OpenShockApiError``."""
        try:
            return await connect(
                url,
                additional_headers=dict(headers),
                user_agent_header=user_agent,
                open_timeout=15,
                ping_interval=20,
                ping_timeout=20,
                max_size=4 * 1024 * 1024,
            )
        except InvalidStatus as exc:
            body = exc.response.body or b""
            raise _rejection(exc.response.status_code, body.decode("utf-8", errors="replace"), url) from exc
        except (InvalidMessage, EOFError, ConnectionError) as exc:
            if isinstance(exc, ConnectionRefusedError):
                raise
            # Behind some proxies a refused upgrade arrives as a response the WebSocket client
            # cannot parse, which hides the status code. Ask again over plain HTTP so a bad
            # token is reported as such instead of looking like a network problem.
            rejection = await _probe_rejection(url, headers, user_agent)
            if rejection is not None:
                raise rejection from exc
            raise

    async def _send_text(self, text: str) -> None:
        ws = self._ws
        if ws is None:
            raise OpenShockConnectionError(f"{type(self).__name__} is not connected")
        try:
            await ws.send(text)
        except ConnectionClosed as exc:
            raise OpenShockConnectionError("The connection was lost while sending") from exc

    def _emit(self, event: Callable[..., Awaitable[None]], *args: Any) -> None:
        """Queue an event emission. Events are delivered in order, off the receive loop."""
        self._queue.put_nowait((event, args))

    # --- internals ---------------------------------------------------------

    async def _dispatch_loop(self, queue: asyncio.Queue[Any]) -> None:
        while True:
            item = await queue.get()
            if item is _SENTINEL:
                return
            emit, args = item
            try:
                await emit(*args)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._log.exception("Unhandled exception while dispatching an event")

    def _mark_connected(self, ws: ClientConnection) -> None:
        self._ws = ws
        self._state = ConnectionState.CONNECTED
        self._connected.set()

    async def _run(self, ws: ClientConnection | None, error: BaseException | None) -> None:
        ever_connected = False
        final: BaseException | None = None
        try:
            while True:
                if ws is None:
                    self._state = ConnectionState.RECONNECTING
                    self._emit(self.on_reconnecting.emit, error)
                    ws = await self._reconnect()
                    self._mark_connected(ws)

                try:
                    try:
                        await self._after_open()
                        self._emit(self.on_reconnected.emit if ever_connected else self.on_connected.emit)
                        ever_connected = True
                        error = await self._pump(ws)
                    except _ServerClose as exc:
                        # A close that arrived together with the handshake gets the same
                        # reconnect decision as one received later.
                        error = exc
                finally:
                    self._ws = None
                    self._connected.clear()
                    await asyncio.shield(self._close_ws(ws))
                await self._after_close(error)
                if isinstance(error, _ServerClose) and not error.allow_reconnect:
                    raise OpenShockConnectionError(f"The server closed the connection: {error}")
                self._log.info("Connection lost (%s), reconnecting", error or "closed")
                ws = None
        except asyncio.CancelledError:
            final = None
        except Exception as exc:
            final = exc
            self._log.error("Session ended: %s", exc)
        finally:
            await self._finalize(final)

    async def _finalize(self, final: BaseException | None) -> None:
        """End the session: release the socket, notify ``on_closed``, stop the dispatcher. Runs once."""
        if self._finalized:
            return
        self._finalized = True
        ws, self._ws = self._ws, None
        self._connected.clear()
        self._state = ConnectionState.DISCONNECTED
        self._close_error = final
        try:
            if ws is not None:
                await self._close_ws(ws)
            await self._after_close(final)
        except Exception:
            self._log.exception("Error during cleanup")
        self._emit(self.on_closed.emit, final)
        self._queue.put_nowait(_SENTINEL)
        self._closed.set()

    async def _reconnect(self) -> ClientConnection:
        attempt = 0
        while True:
            delay = self._retry_policy.next_delay(attempt)
            if delay is None:
                raise OpenShockConnectionError(f"Giving up reconnecting after {attempt} attempts")
            if delay > 0:
                await asyncio.sleep(delay)
            attempt += 1
            try:
                return await self._open()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if self._is_fatal(exc):
                    raise
                self._log.debug("Reconnect attempt %d failed: %s", attempt, exc)

    async def _pump(self, ws: ClientConnection) -> BaseException | None:
        """Receive until the connection ends. Returns what ended it."""
        try:
            async for message in ws:
                text = message if isinstance(message, str) else message.decode("utf-8", errors="replace")
                try:
                    await self._handle(text)
                except _ServerClose as exc:
                    return exc
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self._log.exception("Failed to handle message: %.200s", text)
        except ConnectionClosed as exc:
            return exc
        return None

    @staticmethod
    async def _close_ws(ws: ClientConnection) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(ws.close(), timeout=5)
