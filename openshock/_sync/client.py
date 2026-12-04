# This file is generated from openshock/_async by scripts/unasync.py. Do not edit it by hand.
from __future__ import annotations

from collections.abc import Callable, Mapping
from types import TracebackType
from typing import Any, TypeVar

import httpx

from .._core import DEFAULT_BASE_URL, DEFAULT_TIMEOUT, handle_response, http_user_agent
from ..auth import ApiTokenAuth, Auth, HubTokenAuth
from .resources.account import AccountResource
from .resources.devices import DevicesResource
from .resources.hub import HubResource
from .resources.meta import MetaResource
from .resources.sessions import SessionsResource
from .resources.shares import SharesResource
from .resources.shockers import ShockersResource
from .resources.user_shares import UserSharesResource

T = TypeVar("T")
_SelfT = TypeVar("_SelfT", bound="_BaseClient")


class _BaseClient:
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
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._auth = auth
        self._base_url = base_url.rstrip("/")
        self._app_name = app_name
        self._app_version = app_version
        self._client = httpx.Client(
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

    def close(self) -> None:
        self._client.close()

    def __enter__(self: _SelfT) -> _SelfT:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # --- internal helpers --------------------------------------------------

    def _request(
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
        resp = self._client.request(
            method,
            path,
            params=params,
            json=json,
            headers=dict(self._auth.headers()),
        )
        return handle_response(resp, transform)


class OpenShockClient(_BaseClient):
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
        transport: httpx.BaseTransport | None = None,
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

        self.meta = MetaResource(self)
        self.account = AccountResource(self)
        self.devices = DevicesResource(self)
        self.shockers = ShockersResource(self)
        self.shares = SharesResource(self)
        self.sessions = SessionsResource(self)
        self.user_shares = UserSharesResource(self)


class OpenShockHubClient(_BaseClient):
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
        transport: httpx.BaseTransport | None = None,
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

        self.hub = HubResource(self)
        self.meta = MetaResource(self)
