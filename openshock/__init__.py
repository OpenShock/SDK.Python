"""
Official OpenShock Python SDK. See https://github.com/OpenShock/SDK.Python

- :mod:`openshock.rest` — the REST client, generated from the backend's OpenAPI document
- :mod:`openshock.realtime` — SignalR user hub and live control (needs the ``realtime`` extra)
"""

from ._version import __version__ as __version__
from .client import OpenShockClient as OpenShockClient
from .client import OpenShockHubClient as OpenShockHubClient
from .exceptions import ApiTokenPaused as ApiTokenPaused
from .exceptions import HubInvocationError as HubInvocationError
from .exceptions import HubNotFound as HubNotFound
from .exceptions import HubOffline as HubOffline
from .exceptions import OpenShockApiError as OpenShockApiError
from .exceptions import OpenShockAuthError as OpenShockAuthError
from .exceptions import OpenShockConnectionError as OpenShockConnectionError
from .exceptions import OpenShockError as OpenShockError
from .exceptions import OpenShockNotFound as OpenShockNotFound
from .exceptions import OpenShockRateLimited as OpenShockRateLimited
from .exceptions import Problem as Problem
from .exceptions import ShockerControlError as ShockerControlError
from .exceptions import ShockerNoPermission as ShockerNoPermission
from .exceptions import ShockerNotFoundOrNoAccess as ShockerNotFoundOrNoAccess
from .exceptions import ShockerPaused as ShockerPaused
from .exceptions import TokenPermissionMissing as TokenPermissionMissing
from .exceptions import unwrap as unwrap
