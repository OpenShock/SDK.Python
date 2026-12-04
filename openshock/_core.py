"""Small helpers shared by the REST client wrapper and the realtime clients."""

from __future__ import annotations

import platform
import re
from importlib.metadata import PackageNotFoundError, version

from ._version import __version__

DEFAULT_BASE_URL = "https://api.openshock.app"
DEFAULT_TIMEOUT = 10.0

# ASCII only: HTTP header values cannot carry anything else.
_UA_UNSAFE = re.compile(r"[^\w.\-+ ]", re.ASCII)


def _os_name() -> str:
    system = platform.system()
    return {"Windows": "Windows NT", "Darwin": "macOS", "Linux": "Linux"}.get(system, system or "Unknown OS")


def library_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "unknown"


def build_user_agent(
    *,
    component: str = "",
    app_name: str | None = None,
    app_version: str | None = None,
    libraries: tuple[str, ...] = (),
) -> str:
    """
    Build the SDK User-Agent, e.g.::

        OpenShock.SDK.Python/0.2.0 (Python 3.13.0; Linux; httpx2 2.18.0; MyApp 1.4.0)

    ``app_name`` / ``app_version`` identify the program using the SDK. Setting them is
    strongly encouraged: it lets the OpenShock team tell integrations apart.
    """
    product = "OpenShock.SDK.Python" + (f".{component}" if component else "")
    parts = [f"Python {platform.python_version()}", _os_name()]
    parts += [f"{name} {library_version(name)}" for name in libraries]
    if app_name:
        app = _UA_UNSAFE.sub("", app_name).strip()
        ver = _UA_UNSAFE.sub("", app_version or "").strip()
        if app:
            parts.append(f"{app} {ver}".strip())
    return f"{product}/{__version__} ({'; '.join(parts)})"
