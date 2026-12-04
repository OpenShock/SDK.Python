"""
Realtime clients for OpenShock: the SignalR user hub and live control.

These need the optional ``websockets`` dependency::

    pip install "openshock[realtime]"
"""

try:
    import websockets as _websockets  # noqa: F401
except ModuleNotFoundError as exc:  # pragma: no cover
    raise ModuleNotFoundError(
        'openshock.realtime needs the "websockets" package. Install it with: pip install "openshock[realtime]"'
    ) from exc

from ._events import Event as Event
from ._signalr import SignalRConnection as SignalRConnection
from ._transport import ConnectionState as ConnectionState
from ._transport import RetryPolicy as RetryPolicy
from ._transport import StepRetryPolicy as StepRetryPolicy
from .live_control import LiveControlClient as LiveControlClient
from .live_control import LiveControlRetryPolicy as LiveControlRetryPolicy
from .live_control import gateway_ws_url as gateway_ws_url
from .models import BasicShockerInfo as BasicShockerInfo
from .models import ControlLog as ControlLog
from .models import HubControlLogSender as HubControlLogSender
from .models import HubOnlineState as HubOnlineState
from .models import HubUpdateType as HubUpdateType
from .models import LiveResponseType as LiveResponseType
from .models import OtaUpdateProgressTask as OtaUpdateProgressTask
from .user_hub import USER_HUB_RETRY_POLICY as USER_HUB_RETRY_POLICY
from .user_hub import UserHubClient as UserHubClient
