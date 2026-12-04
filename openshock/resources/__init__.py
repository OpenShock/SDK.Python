"""Resource classes behind ``client.<resource>``. Exposed for type annotations."""

from .._async.resources.account import AsyncAccountResource as AsyncAccountResource
from .._async.resources.devices import AsyncDevicesResource as AsyncDevicesResource
from .._async.resources.hub import AsyncHubResource as AsyncHubResource
from .._async.resources.meta import AsyncMetaResource as AsyncMetaResource
from .._async.resources.sessions import AsyncSessionsResource as AsyncSessionsResource
from .._async.resources.shares import AsyncSharesResource as AsyncSharesResource
from .._async.resources.shockers import AsyncShockersResource as AsyncShockersResource
from .._async.resources.user_shares import AsyncUserSharesResource as AsyncUserSharesResource
from .._sync.resources.account import AccountResource as AccountResource
from .._sync.resources.devices import DevicesResource as DevicesResource
from .._sync.resources.hub import HubResource as HubResource
from .._sync.resources.meta import MetaResource as MetaResource
from .._sync.resources.sessions import SessionsResource as SessionsResource
from .._sync.resources.shares import SharesResource as SharesResource
from .._sync.resources.shockers import ShockersResource as ShockersResource
from .._sync.resources.user_shares import UserSharesResource as UserSharesResource
