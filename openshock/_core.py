"""IO-free pieces shared by the sync client, the async client and the realtime clients."""

from __future__ import annotations

import platform
import re
from collections.abc import Callable
from typing import Any, TypeVar

import httpx

from ._version import __version__
from .exceptions import OpenShockApiError, error_from_response

T = TypeVar("T")

DEFAULT_BASE_URL = "https://api.openshock.app"
DEFAULT_TIMEOUT = 10.0

_UA_UNSAFE = re.compile(r"[^\w.\-+ ]")


def _os_name() -> str:
    system = platform.system()
    return {"Windows": "Windows NT", "Darwin": "macOS", "Linux": "Linux"}.get(system, system or "Unknown OS")


def build_user_agent(
    *,
    component: str = "",
    app_name: str | None = None,
    app_version: str | None = None,
    libraries: dict[str, str] | None = None,
) -> str:
    """
    Build the SDK User-Agent, e.g.::

        OpenShock.SDK.Python/0.2.0 (Python 3.13.0; Linux; httpx 0.28.1; MyApp 1.4.0)

    ``app_name`` / ``app_version`` identify the program using the SDK. Setting them is
    strongly encouraged: it lets the OpenShock team tell integrations apart.
    """
    product = "OpenShock.SDK.Python" + (f".{component}" if component else "")
    parts = [f"Python {platform.python_version()}", _os_name()]
    for name, ver in (libraries or {}).items():
        parts.append(f"{name} {ver}")
    if app_name:
        app = _UA_UNSAFE.sub("", app_name).strip()
        ver = _UA_UNSAFE.sub("", app_version or "").strip()
        if app:
            parts.append(f"{app} {ver}".strip())
    return f"{product}/{__version__} ({'; '.join(parts)})"


def http_user_agent(app_name: str | None, app_version: str | None) -> str:
    return build_user_agent(app_name=app_name, app_version=app_version, libraries={"httpx": httpx.__version__})


def _retry_after(resp: httpx.Response) -> float | None:
    raw = resp.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def error_from_httpx(resp: httpx.Response) -> OpenShockApiError:
    try:
        body_json: Any = resp.json()
    except ValueError:
        body_json = None
    return error_from_response(
        status_code=resp.status_code,
        body_text=resp.text,
        body_json=body_json,
        method=resp.request.method,
        url=str(resp.request.url),
        retry_after=_retry_after(resp),
    )


def handle_response(resp: httpx.Response, transform: Callable[[Any], T] | None = None) -> T | Any:
    """
    Turn a completed response into a payload, or raise the matching ``OpenShockApiError``.

    2xx bodies are returned JSON-decoded when possible, else as text (``None`` when empty).
    Legacy ``{"message", "data"}`` envelopes are *not* unwrapped here; resources do that.
    """
    if not resp.is_success:
        raise error_from_httpx(resp)

    payload: Any
    if not resp.content:
        payload = None
    else:
        try:
            payload = resp.json()
        except ValueError:
            payload = resp.text

    if transform is not None:
        return transform(payload)
    return payload


def unwrap(payload: Any) -> Any:
    """Unwrap the legacy ``{"message": ..., "data": ...}`` envelope if present."""
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def unwrap_list(payload: Any) -> list[Any]:
    data = unwrap(payload)
    return data if isinstance(data, list) else []
