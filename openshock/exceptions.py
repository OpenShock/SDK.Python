from __future__ import annotations

import contextlib
import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TypeVar, overload
from uuid import UUID

if TYPE_CHECKING:
    from .rest.models import OpenShockProblem, ProblemDetails
    from .rest.types import Response

_T = TypeVar("_T")


def _status(value: Any, fallback: int | None) -> int:
    if isinstance(value, bool):
        value = None
    try:
        return int(value) if value else int(fallback or 0)
    except (TypeError, ValueError):
        return int(fallback or 0)


# Routes that carry a credential in the path. Exception messages end up in logs, so the
# credential is replaced before the URL is put into one.
_SECRET_PATHS = re.compile(r"(/device/pair/|/shares/code/|/password-reset/[^/?#]+/)[^/?#]+")


def redact_url(url: str) -> str:
    """Remove credentials (pair codes, reset secrets, share codes, the query string) from a URL."""
    return _SECRET_PATHS.sub(r"\1***", url.split("?", 1)[0])


@dataclass(frozen=True)
class Problem:
    """An RFC 7807 problem document as returned by the OpenShock backend."""

    type: str
    title: str
    status: int
    detail: str | None = None
    request_id: str | None = None
    #: Problem-specific members, e.g. ``shockerId`` or ``requiredPermission``.
    extensions: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, status: int | None = None) -> Problem:
        """Build from a decoded body. A missing or malformed ``status`` falls back to the HTTP status."""
        known = {"type", "title", "status", "detail", "requestid", "traceid"}
        return cls(
            type=str(data.get("type") or ""),
            title=str(data.get("title") or ""),
            status=_status(data.get("status"), status),
            detail=data.get("detail"),
            request_id=data.get("requestId") or data.get("traceId"),
            extensions={k: v for k, v in data.items() if k.lower() not in known},
        )


class OpenShockError(Exception):
    """Base error for everything raised by the OpenShock SDK."""


class OpenShockApiError(OpenShockError):
    """
    The backend answered with a non-2xx response.

    ``status_code`` is always set. ``problem`` holds the parsed problem document when the
    backend sent one; ``problem.type`` (e.g. ``"Shocker.Control.Paused"``) is the stable
    identifier to branch on.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 0,
        problem: Problem | None = None,
        body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.problem = problem
        self.body = body

    @property
    def problem_type(self) -> str | None:
        return self.problem.type if self.problem else None


class OpenShockAuthError(OpenShockApiError):
    """Authentication / authorization failed (401/403)."""


class OpenShockNotFound(OpenShockApiError):
    """Resource not found (404)."""


class OpenShockRateLimited(OpenShockApiError):
    """Too many requests (429). ``retry_after`` is the server-suggested wait in seconds, if any."""

    def __init__(self, message: str, *, retry_after: float | None = None, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class TokenPermissionMissing(OpenShockAuthError):
    """The API token lacks a permission this endpoint requires."""

    @property
    def required_permission(self) -> str | None:
        value = _ext(self.problem, "requiredPermission")
        return str(value) if value is not None else None

    @property
    def granted_permissions(self) -> list[str]:
        return list(_ext(self.problem, "grantedPermissions") or [])


class ApiTokenPaused(OpenShockAuthError):
    """The API token is paused and may not control shockers."""


class HubNotFound(OpenShockNotFound):
    """The hub does not exist or you have no access to it."""


class HubOffline(OpenShockNotFound):
    """The hub exists but is not currently connected to a gateway."""


class ShockerControlError(OpenShockApiError):
    """A control request was rejected for a specific shocker."""

    @property
    def shocker_id(self) -> UUID | None:
        raw = _ext(self.problem, "shockerId")
        try:
            return UUID(raw) if raw else None
        except (ValueError, TypeError, AttributeError):
            return None


class ShockerNotFoundOrNoAccess(ShockerControlError, OpenShockNotFound):
    """The shocker does not exist or is not shared with you."""


class ShockerPaused(ShockerControlError):
    """The shocker (or the share it is controlled through) is paused."""


class ShockerNoPermission(ShockerControlError, OpenShockAuthError):
    """You are not permitted to use this control type on the shocker."""


class OpenShockConnectionError(OpenShockError):
    """A realtime connection could not be established or was lost for good."""


class HubInvocationError(OpenShockError):
    """The SignalR hub reported an error for a method invocation."""


def _ext(problem: Problem | None, key: str) -> Any:
    if problem is None:
        return None
    for k, v in problem.extensions.items():
        if k.lower() == key.lower():
            return v
    return None


#: Problem ``type`` -> exception class. Anything not listed falls back to the HTTP status.
PROBLEM_TYPES: dict[str, type[OpenShockApiError]] = {
    "Shocker.Control.NotFound": ShockerNotFoundOrNoAccess,
    "Shocker.Control.Paused": ShockerPaused,
    "Shocker.Control.NoPermission": ShockerNoPermission,
    "Device.NotFound": HubNotFound,
    "Device.NotOnline": HubOffline,
    "Websocket.LiveControl.HubNotFound": HubNotFound,
    "Websocket.LiveControl.HubNotConnected": HubOffline,
    "Authorization.Token.PermissionMissing": TokenPermissionMissing,
    "ApiToken.Paused": ApiTokenPaused,
}


def error_from_response(
    *,
    status_code: int,
    body_text: str,
    body_json: Any = None,
    method: str = "",
    url: str = "",
    retry_after: float | None = None,
) -> OpenShockApiError:
    """Build the most specific exception for a non-2xx response."""
    problem: Problem | None = None
    text: str | None = None
    if isinstance(body_json, dict):
        if "type" in body_json or "title" in body_json:
            problem = Problem.from_dict(body_json, status=status_code)
        text = body_json.get("message") or body_json.get("detail") or body_json.get("title")
    text = text or body_text or f"HTTP {status_code}"

    where = f" calling {method} {redact_url(url)}".rstrip() if method or url else ""
    message = f"{status_code}{where}: {text}"
    kwargs: dict[str, Any] = {"status_code": status_code, "problem": problem, "body": body_text}

    cls = PROBLEM_TYPES.get(problem.type) if problem else None
    if cls is None:
        if status_code in (401, 403):
            cls = OpenShockAuthError
        elif status_code == 404:
            cls = OpenShockNotFound
        elif status_code == 429:
            return OpenShockRateLimited(message, retry_after=retry_after, **kwargs)
        else:
            cls = OpenShockApiError
    return cls(message, **kwargs)


def _is_problem_model(value: Any) -> bool:
    """True for the generated problem models (OpenShockProblem, ProblemDetails and their variants)."""
    return (
        hasattr(value, "to_dict") and hasattr(value, "title") and hasattr(value, "type_") and hasattr(value, "status")
    )


@overload
def unwrap(result: Response[_T | OpenShockProblem | ProblemDetails]) -> _T: ...
@overload
def unwrap(result: Response[_T | OpenShockProblem]) -> _T: ...
@overload
def unwrap(result: Response[_T]) -> _T: ...
@overload
def unwrap(result: _T | OpenShockProblem | ProblemDetails | None) -> _T: ...
def unwrap(result: Any) -> Any:
    """
    Narrow the result of a generated API function to its success value.

    The generated functions are typed as returning ``Model | OpenShockProblem | None``,
    because the plain generated client hands problems back instead of raising them.
    ``unwrap`` removes the non-success cases, raising if it is given one::

        hubs = unwrap(shocker_list_shockers.sync(client=client)).data

    With :class:`openshock.OpenShockClient` errors are already raised when the response
    arrives, so there ``unwrap`` only serves the type checker. It accepts the result of
    ``sync()`` / ``asyncio()`` as well as a ``Response`` from the ``*_detailed()`` variants.
    """
    # A detailed Response: has the raw status and body.
    if hasattr(result, "status_code") and hasattr(result, "content") and hasattr(result, "parsed"):
        status = int(result.status_code)
        if 200 <= status < 300:
            return result.parsed
        text = bytes(result.content or b"").decode("utf-8", errors="replace")
        try:
            body_json = json.loads(text) if text else None
        except ValueError:
            body_json = None
        retry_after = None
        with contextlib.suppress(TypeError, ValueError, AttributeError):
            retry_after = float(result.headers.get("Retry-After"))
        raise error_from_response(status_code=status, body_text=text, body_json=body_json, retry_after=retry_after)

    if _is_problem_model(result):
        body = result.to_dict()
        status = body.get("status")
        raise error_from_response(
            status_code=int(status) if isinstance(status, int) else 0,
            body_text=json.dumps(body),
            body_json=body,
        )
    return result
