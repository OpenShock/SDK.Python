"""Public home of the REST clients. The sync classes are generated from the async ones."""

from ._async.client import AsyncOpenShockClient as AsyncOpenShockClient
from ._async.client import AsyncOpenShockHubClient as AsyncOpenShockHubClient
from ._sync.client import OpenShockClient as OpenShockClient
from ._sync.client import OpenShockHubClient as OpenShockHubClient
