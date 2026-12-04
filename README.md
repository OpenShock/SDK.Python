# OpenShock Python SDK

[![CI](https://github.com/OpenShock/SDK.Python/actions/workflows/ci.yml/badge.svg)](https://github.com/OpenShock/SDK.Python/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/openshock)](https://pypi.org/project/openshock/)
[![Python](https://img.shields.io/pypi/pyversions/openshock)](https://pypi.org/project/openshock/)
[![License](https://img.shields.io/github/license/OpenShock/SDK.Python)](LICENSE)

The official OpenShock Python SDK to integrate with an OpenShock backend easily.

- **REST API** — typed client for the whole user API, sync and async
- **Realtime events** — SignalR user hub: hub online state, executed commands, firmware updates
- **Live control** — stream intensity to shockers in real time
- Typed models and enums, typed errors, automatic reconnects, Python 3.10+

## Install

```bash
pip install openshock               # REST client only
pip install "openshock[realtime]"   # + SignalR user hub and live control
```

### Pure-Python install

The base install is pure Python. The `realtime` extra pulls in `websockets`, whose wheels
include an optional C accelerator. To install without any compiled code, build it from
source with the extension switched off (no compiler needed):

```bash
BUILD_EXTENSION=no pip install --no-binary websockets "openshock[realtime]"
```

On Windows PowerShell:

```powershell
$env:BUILD_EXTENSION = "no"
pip install --no-binary websockets "openshock[realtime]"
```

## Quick start

```python
from openshock import Control, ControlType, OpenShockClient

with OpenShockClient(api_token="your-api-token", app_name="MyApp", app_version="1.0.0") as client:
    # Your hubs and their shockers
    for hub in client.shockers.list_own():
        for shocker in hub.shockers:
            print(hub.name, shocker.name, shocker.id)

    # Vibrate at 50% for one second
    client.shockers.control(
        [Control(id="shocker-uuid", type=ControlType.VIBRATE, intensity=50, duration=1000)],
        custom_name="MyApp",
    )
```

Create API tokens at [openshock.app](https://openshock.app) under Settings > API Tokens.

Please set `app_name` / `app_version`: they end up in the `User-Agent` header and let the
OpenShock team tell integrations apart.

### Async

Every client has an async twin with the same resources and methods:

```python
import asyncio
from openshock import AsyncOpenShockClient


async def main():
    async with AsyncOpenShockClient(api_token="your-api-token") as client:
        stats = await client.meta.online_stats()
        print(f"Devices online: {stats.devices_online}")


asyncio.run(main())
```

## Resources

| Resource | Description | Example |
|----------|-------------|---------|
| `client.meta` | Backend info and stats | `client.meta.backend_info()` |
| `client.account` | User info and API tokens | `client.account.user_self()` |
| `client.devices` | Hub (device) management | `client.devices.list()` |
| `client.shockers` | Shocker CRUD, control, logs | `client.shockers.control(...)` |
| `client.shares` | Public share links and codes | `client.shares.list_public()` |
| `client.user_shares` | User-to-user shares (V2) | `client.user_shares.get()` |
| `client.sessions` | Login session management | `client.sessions.list()` |

## Errors

Every non-2xx response raises a subclass of `OpenShockApiError`, which carries
`status_code` and, when the backend sent one, the parsed `problem` document.

```python
from openshock import OpenShockApiError, ShockerNoPermission, ShockerNotFoundOrNoAccess, ShockerPaused

try:
    client.shockers.control([...])
except ShockerPaused as e:
    print("paused:", e.shocker_id)
except (ShockerNotFoundOrNoAccess, ShockerNoPermission) as e:
    print("not allowed:", e.shocker_id)
except OpenShockApiError as e:
    print(e.status_code, e.problem_type, e)
```

| Exception | Raised when |
|-----------|-------------|
| `OpenShockAuthError` | 401 / 403 |
| `TokenPermissionMissing` | the API token lacks a permission (`.required_permission`) |
| `ApiTokenPaused` | the API token is paused |
| `OpenShockNotFound` | 404 |
| `HubNotFound`, `HubOffline` | hub lookups, e.g. `client.devices.gateway()` |
| `ShockerNotFoundOrNoAccess`, `ShockerPaused`, `ShockerNoPermission` | a control request was rejected (`.shocker_id`) |
| `OpenShockRateLimited` | 429 (`.retry_after`) |
| `OpenShockConnectionError` | a realtime connection failed for good |

## Realtime: user hub

`UserHubClient` connects to the SignalR user hub. It needs `openshock[realtime]` and asyncio.

```python
import asyncio
from openshock.realtime import UserHubClient


async def main():
    async with UserHubClient("your-api-token", app_name="MyApp", app_version="1.0.0") as hub:

        @hub.on_hub_status
        def on_status(states):
            for state in states:
                print(state.device, "online" if state.online else "offline", state.firmware_version)

        @hub.on_log
        async def on_log(sender, logs):
            for log in logs:
                print(f"{sender.custom_name or sender.name}: {log.type} {log.intensity}% on {log.shocker.name}")

        await hub.wait_closed()


asyncio.run(main())
```

| Event | Arguments |
|-------|-----------|
| `on_welcome` | `connection_id` |
| `on_hub_status` | `list[HubOnlineState]` |
| `on_log` | `sender, list[ControlLog]` |
| `on_hub_update` | `hub_id, HubUpdateType` |
| `on_ota_install_started` | `hub_id, update_id, version` |
| `on_ota_install_progress` | `hub_id, update_id, OtaUpdateProgressTask, progress` |
| `on_ota_install_failed` | `hub_id, update_id, fatal, message` |
| `on_ota_rollback`, `on_ota_install_succeeded` | `hub_id, update_id` |
| `on_connected`, `on_reconnected` | — |
| `on_reconnecting`, `on_closed` | `error` |

Handlers can be plain functions or coroutines. Subscribe with the decorator form shown
above or with `hub.on_log.subscribe(handler)`, which returns an unsubscribe function.
`hub.on("MethodName", handler)` subscribes to hub methods the SDK has no typed event for.

Commands can be sent over the same connection: `await hub.control([...], custom_name="MyApp")`.
`set_captive_portal`, `emergency_stop`, `ota_install` and `reboot` exist too, but the
backend only honours them for user-session connections, not API tokens.

The connection reconnects on its own (immediately, then after 2s, 10s, and every 30s).
Pass `retry_policy=` to change that. If the token is rejected or revoked the session ends:
`on_closed` receives the error and `wait_closed()` raises it.

> **Naming:** `UserHubClient` is the realtime connection for a *user*. `OpenShockHubClient`
> (below) is the REST client a hub *device* uses. The C# SDK calls the former `OpenShockHubClient`.

## Realtime: live control

Live control is a stream: you keep telling the hub what a shocker should be doing right now,
and it stops shortly after you stop. `LiveControlClient` handles the gateway lookup, the tick
rate the gateway asks for, pings and reconnects.

```python
import asyncio
from openshock import ControlType
from openshock.realtime import LiveControlClient


async def main():
    async with LiveControlClient("hub-uuid", api_token="your-api-token") as live:
        await live.wait_connected()

        # Ramp vibration from 0 to 50 over five seconds
        for intensity in range(0, 51):
            live.intake_frame("shocker-uuid", ControlType.VIBRATE, intensity)
            await asyncio.sleep(0.1)


asyncio.run(main())
```

- `intake_frame()` never blocks. The latest value per shocker is sent on every tick and
  dropped after a short hold window (2.5 ticks, or `hold_for=` seconds), so call it again to keep going.
- `release()` stops sending immediately; `send_frame()` sends a single frame right away.
- `live.tps`, `live.latency_ms`, `live.hub_connected` expose the current state.
- Events: `on_hub_connected`, `on_hub_not_connected`, `on_tps`, `on_latency`, `on_rejected`
  (e.g. `SHOCKER_PAUSED`, `SHOCKER_MISSING_LIVE_PERMISSION`), plus the connection events above.
- While the hub is offline the client keeps retrying in the background (0s, 5s, 10s, then every 30s).
- Pass `client=` to reuse an `AsyncOpenShockClient`, or `gateway=` to skip the lookup.

The shockers need the *live* permission for your account.

## Hub (device) endpoints

For the endpoints a hub itself calls, use `OpenShockHubClient` with a device token:

```python
from openshock import OpenShockHubClient

with OpenShockHubClient(hub_token="device-token") as hub:
    lcg = hub.hub.assign_lcg()
    print(f"Connect to {lcg.host}:{lcg.port}")
```

## Models and enums

Responses are parsed into typed dataclasses (`Shocker`, `Device`, `Token`, `ShockerLog`, …).
Enums such as `ControlType`, `ShockerModelType` and `PermissionType` are string enums:

```python
ControlType.SHOCK == "Shock"  # True, plain strings keep working everywhere
ControlType("vibrate")  # case-insensitive lookup
PermissionType("some.new.permission").is_known  # False, unknown values never raise
```

## Self-hosting

```python
client = OpenShockClient(api_token="your-token", base_url="https://api.your-instance.com")
hub = UserHubClient("your-token", base_url="https://api.your-instance.com")
```

## Examples

Standalone example programs live in [`examples/`](examples), one folder each:

| Folder | Shows |
|--------|-------|
| [`rest_quickstart`](examples/rest_quickstart) | Sync REST client: list hubs, shockers and shares |
| [`async_control`](examples/async_control) | Async REST client: send a command, handle typed errors |
| [`realtime_events`](examples/realtime_events) | SignalR user hub: print live events for your account |
| [`live_control`](examples/live_control) | Live control: stream intensity to a shocker |

They read `OPENSHOCK_API_TOKEN` (and `OPENSHOCK_API_URL` for self-hosted instances) from the environment.

## Development

```bash
git clone https://github.com/OpenShock/SDK.Python.git
cd SDK.Python
pip install -e ".[dev]"

ruff format .               # format
ruff check .                # lint
mypy openshock/             # type check
pytest                      # test
```

The sync client is generated from the async one. Edit code under `openshock/_async/`,
then run `python scripts/unasync.py` to regenerate `openshock/_sync/`. CI fails if the
two are out of step.

## License

[MIT](LICENSE)

## Security

Found a security vulnerability? **Please do not open a public issue.** Report it privately as described in the [OpenShock security policy](https://github.com/OpenShock/.github/blob/master/SECURITY.md).

## Sponsor

You can support the OpenShock dev team here: [Sponsor OpenShock](https://github.com/sponsors/OpenShock)
