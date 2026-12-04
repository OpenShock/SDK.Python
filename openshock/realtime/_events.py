from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from collections.abc import Callable
from typing import Generic, ParamSpec, TypeVar

P = ParamSpec("P")
F = TypeVar("F", bound=Callable[..., object])

logger = logging.getLogger("openshock.realtime")


class Event(Generic[P]):
    """
    A subscribable event. Handlers may be plain functions or coroutine functions.

    Subscribe with the decorator form or with :meth:`subscribe`::

        @hub.on_log
        async def handle(sender, logs): ...

        unsubscribe = hub.on_log.subscribe(handle)
        unsubscribe()

    An exception raised by a handler is logged and does not affect other handlers
    or the connection.
    """

    def __init__(self, name: str = "event") -> None:
        self.name = name
        self._handlers: list[Callable[P, object]] = []

    def subscribe(self, handler: Callable[P, object]) -> Callable[[], None]:
        """Add a handler. Returns a function that removes it again."""
        self._handlers.append(handler)

        def unsubscribe() -> None:
            self.unsubscribe(handler)

        return unsubscribe

    def unsubscribe(self, handler: Callable[P, object]) -> None:
        with contextlib.suppress(ValueError):
            self._handlers.remove(handler)

    def __call__(self, handler: F) -> F:
        """Decorator form of :meth:`subscribe`."""
        self._handlers.append(handler)
        return handler

    def __len__(self) -> int:
        return len(self._handlers)

    async def emit(self, *args: P.args, **kwargs: P.kwargs) -> None:
        for handler in list(self._handlers):
            try:
                result = handler(*args, **kwargs)
                if inspect.isawaitable(result):
                    await result
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Unhandled exception in %s handler %r", self.name, handler)
