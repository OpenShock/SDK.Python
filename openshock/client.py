"""
Preconfigured clients for the generated REST API (:mod:`openshock.rest`).

The generated client classes know nothing about OpenShock's header names or defaults.
These thin subclasses fill them in; everything else, including every endpoint, is generated.
"""

from __future__ import annotations

import contextlib
from typing import Any

import httpx2

from ._core import DEFAULT_BASE_URL, DEFAULT_TIMEOUT, build_user_agent
from .exceptions import OpenShockApiError, error_from_response
from .rest.client import AuthenticatedClient


def _error_for(response: httpx2.Response) -> OpenShockApiError:
    try:
        body_json: Any = response.json()
    except ValueError:
        body_json = None
    retry_after: float | None = None
    with contextlib.suppress(KeyError, ValueError):
        retry_after = float(response.headers["Retry-After"])
    return error_from_response(
        status_code=response.status_code,
        body_text=response.text,
        body_json=body_json,
        method=response.request.method,
        url=str(response.request.url),
        retry_after=retry_after,
    )


def _raise_for_error(response: httpx2.Response) -> None:
    if not response.is_success:
        response.read()
        raise _error_for(response)


async def _raise_for_error_async(response: httpx2.Response) -> None:
    if not response.is_success:
        await response.aread()
        raise _error_for(response)


class _PresetClient(AuthenticatedClient):
    _header_name = ""

    def __init__(
        self,
        credential: str | None = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        app_name: str | None = None,
        app_version: str | None = None,
        timeout: httpx2.Timeout | float | None = DEFAULT_TIMEOUT,
        headers: dict[str, str] | None = None,
        raise_on_error: bool = True,
        raise_on_unexpected_status: bool = True,
        # Accepted so the generated with_headers()/with_cookies()/with_timeout() can rebuild us.
        token: str | None = None,
        prefix: str = "",
        auth_header_name: str | None = None,
        **kwargs: Any,
    ) -> None:
        credential = credential if credential is not None else token
        if not credential:
            raise ValueError(f"A token for the {self._header_name} header is required.")
        merged = dict(headers or {})
        merged.setdefault(
            "User-Agent", build_user_agent(app_name=app_name, app_version=app_version, libraries=("httpx2",))
        )
        if isinstance(timeout, int | float):
            timeout = httpx2.Timeout(timeout)
        super().__init__(
            base_url.rstrip("/"),
            credential,
            prefix,
            auth_header_name or self._header_name,
            raise_on_unexpected_status=raise_on_unexpected_status,
            headers=merged,
            timeout=timeout,
            **kwargs,
        )
        self._raise_on_error = raise_on_error

    def get_httpx_client(self) -> httpx2.Client:
        client = super().get_httpx_client()
        hooks = client.event_hooks["response"]
        if self._raise_on_error and _raise_for_error not in hooks:
            hooks.append(_raise_for_error)
        return client

    def get_async_httpx_client(self) -> httpx2.AsyncClient:
        client = super().get_async_httpx_client()
        hooks = client.event_hooks["response"]
        if self._raise_on_error and _raise_for_error_async not in hooks:
            hooks.append(_raise_for_error_async)
        return client

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def auth_headers(self) -> dict[str, str]:
        """The authentication header this client sends, for use outside the REST API."""
        return {self.auth_header_name: self.token}


class OpenShockClient(_PresetClient):
    """
    Client for the user-facing REST API, authenticated with an API token.

    Pass it as ``client=`` to the functions under :mod:`openshock.rest.api`. Every endpoint
    has a blocking and an asyncio form, and the same client serves both::

        from openshock import OpenShockClient, unwrap
        from openshock.rest.api.shockers import shocker_list_shockers

        with OpenShockClient("your-api-token", app_name="MyApp", app_version="1.0") as client:
            hubs = unwrap(shocker_list_shockers.sync(client=client)).data

        async with OpenShockClient("your-api-token") as client:
            hubs = unwrap(await shocker_list_shockers.asyncio(client=client)).data

    ``app_name`` / ``app_version`` identify your program in the User-Agent header.

    Unlike the plain generated client, a non-2xx answer raises the matching
    :class:`~openshock.exceptions.OpenShockApiError` subclass instead of being returned.
    Pass ``raise_on_error=False`` to get the generated behaviour back.
    """

    _header_name = "OpenShockToken"

    def __init__(self, api_token: str | None = None, **kwargs: Any) -> None:
        super().__init__(api_token, **kwargs)


class OpenShockHubClient(_PresetClient):
    """
    Client for the endpoints a hub (the ESP32 device) itself calls, authenticated with
    its device token. See :mod:`openshock.rest.api.hub_endpoints`.

    To receive realtime user events use :class:`openshock.realtime.UserHubClient` instead.
    """

    _header_name = "DeviceToken"

    def __init__(self, hub_token: str | None = None, **kwargs: Any) -> None:
        super().__init__(hub_token, **kwargs)
