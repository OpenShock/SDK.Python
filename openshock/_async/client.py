from __future__ import annotations

from collections.abc import Callable, Mapping
from types import TracebackType
from typing import Any, TypeVar

import httpx

from .._core import DEFAULT_BASE_URL, DEFAULT_TIMEOUT, handle_response, http_user_agent
from ..auth import ApiTokenAuth, Auth, HubTokenAuth
from .resources.account import AsyncAccountResource
from .resources.devices import AsyncDevicesResource
from .resources.hub import AsyncHubResource
from .resources.meta import AsyncMetaResource
from .resources.sessions import AsyncSessionsResource
from .resources.shares import AsyncSharesResource
from .resources.shockers import AsyncShockersResource
from .resources.user_shares import AsyncUserSharesResource

T = TypeVar("T")
_SelfT = TypeVar("_SelfT", bound="_AsyncBaseClient")


class _AsyncBaseClient:
    """
    Internal base client that handles HTTP, auth and error mapping.
    Concrete clients subclass this and attach resources.
    """

    def __init__(
        self,
        *,
        auth: Auth,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        app_name: str | None = None,
        app_version: str | None = None,
        headers: Mapping[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._auth = auth
        self._base_url = base_url.rstrip("/")
        self._app_name = app_name
        self._app_version = app_version
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=timeout,
            transport=transport,
            headers={**(headers or {}), "User-Agent": http_user_agent(app_name, app_version)},
        )

    # --- introspection -----------------------------------------------------

    @property
    def auth(self) -> Auth:
        return self._auth

    @property
    def base_url(self) -> str:
        return self._base_url

    # --- lifecycle ---------------------------------------------------------

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self: _SelfT) -> _SelfT:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    # --- internal helpers --------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        transform: Callable[[Any], T] | None = None,
    ) -> T | Any:
        """
        Perform an HTTP request and return the parsed payload for 2xx responses
        (JSON-decoded when possible, otherwise text, ``None`` for an empty body).

        On non-2xx an :class:`~openshock.exceptions.OpenShockApiError` subclass is raised;
        see :func:`openshock.exceptions.error_from_response` for the mapping.
        """
        resp = await self._client.request(
            method,
            path,
            params=params,
            json=json,
            headers=dict(self._auth.headers()),
        )
        return handle_response(resp, transform)


class AsyncOpenShockClient(_AsyncBaseClient):
    """
    High-level client for the *user* OpenShock REST API (ApiToken-based).

    ``app_name`` / ``app_version`` identify your program in the User-Agent header.
    """

    def __init__(
        self,
        *,
        auth: ApiTokenAuth | None = None,
        api_token: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        app_name: str | None = None,
        app_version: str | None = None,
        headers: Mapping[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if auth is not None and api_token is not None:
            raise ValueError("Provide either `auth` or `api_token`, not both.")

        if auth is None:
            if api_token is None:
                raise ValueError("You must provide either `auth` or `api_token`.")
            auth = ApiTokenAuth(api_token)

        super().__init__(
            auth=auth,
            base_url=base_url,
            timeout=timeout,
            app_name=app_name,
            app_version=app_version,
            headers=headers,
            transport=transport,
        )

        self.meta = AsyncMetaResource(self)
        self.account = AsyncAccountResource(self)
        self.devices = AsyncDevicesResource(self)
        self.shockers = AsyncShockersResource(self)
        self.shares = AsyncSharesResource(self)
        self.sessions = AsyncSessionsResource(self)
        self.user_shares = AsyncUserSharesResource(self)


class AsyncOpenShockHubClient(_AsyncBaseClient):
    """
    High-level client for the *hub/device* OpenShock REST API (DeviceToken-based).

    This is what a hub (the ESP32 device) itself talks to. To receive realtime user
    events use :class:`openshock.realtime.UserHubClient` instead.
    """

    def __init__(
        self,
        *,
        auth: HubTokenAuth | None = None,
        hub_token: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        app_name: str | None = None,
        app_version: str | None = None,
        headers: Mapping[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if auth is not None and hub_token is not None:
            raise ValueError("Provide either `auth` or `hub_token`, not both.")

        if auth is None:
            if hub_token is None:
                raise ValueError("You must provide either `auth` or `hub_token`.")
            auth = HubTokenAuth(hub_token)

        super().__init__(
            auth=auth,
            base_url=base_url,
            timeout=timeout,
            app_name=app_name,
            app_version=app_version,
            headers=headers,
            transport=transport,
        )

        self.hub = AsyncHubResource(self)
        self.meta = AsyncMetaResource(self)
