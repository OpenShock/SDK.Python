"""REST client behaviour against a mocked transport: requests sent, responses parsed, errors mapped."""

import json
from uuid import UUID

import httpx
import pytest

from openshock import (
    AsyncOpenShockClient,
    Control,
    ControlType,
    HubOffline,
    OpenShockApiError,
    OpenShockAuthError,
    OpenShockClient,
    OpenShockNotFound,
    OpenShockRateLimited,
    PermissionType,
    ShockerModelType,
    ShockerNoPermission,
    ShockerNotFoundOrNoAccess,
    ShockerPaused,
    TokenPermissionMissing,
)

HUB = "11111111-1111-1111-1111-111111111111"
SHOCKER = "22222222-2222-2222-2222-222222222222"
USER = "33333333-3333-3333-3333-333333333333"

OWN_SHOCKERS = {
    "message": "",
    "data": [
        {
            "id": HUB,
            "name": "My Hub",
            "createdOn": "2024-06-01T12:00:00.1234567Z",
            "shockers": [
                {
                    "id": SHOCKER,
                    "rfId": 1234,
                    "model": "CaiXianlin",
                    "name": "Leg",
                    "isPaused": False,
                    "createdOn": "2024-06-01T12:00:00Z",
                    "permissions": {"vibrate": True, "sound": True, "shock": False, "live": True},
                    "limits": {"intensity": 50, "duration": None},
                }
            ],
        }
    ],
}


def problem(type_: str, status: int, **extra):
    body = {"type": type_, "title": "Nope", "status": status, "requestId": "req-1", **extra}
    return httpx.Response(status, json=body, headers={"Content-Type": "application/problem+json"})


class Recorder:
    """Mock transport handler that records requests and answers from a route table."""

    def __init__(self, routes):
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.routes[(request.method, request.url.path)]
        return response(request) if callable(response) else response

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]

    def last_json(self):
        return json.loads(self.last.content)


def sync_client(routes, **kwargs):
    recorder = Recorder(routes)
    return OpenShockClient(api_token="tok", transport=httpx.MockTransport(recorder), **kwargs), recorder


def async_client(routes, **kwargs):
    recorder = Recorder(routes)
    return AsyncOpenShockClient(api_token="tok", transport=httpx.MockTransport(recorder), **kwargs), recorder


class TestRequests:
    def test_auth_and_user_agent_headers(self):
        client, rec = sync_client(
            {("GET", "/1/shockers/own"): httpx.Response(200, json=OWN_SHOCKERS)},
            app_name="MyApp",
            app_version="1.2.3",
        )
        client.shockers.list_own()
        assert rec.last.headers["OpenShockToken"] == "tok"
        ua = rec.last.headers["User-Agent"]
        assert ua.startswith("OpenShock.SDK.Python/")
        assert "MyApp 1.2.3" in ua
        assert "httpx" in ua

    def test_list_own_is_typed(self):
        client, _ = sync_client({("GET", "/1/shockers/own"): httpx.Response(200, json=OWN_SHOCKERS)})
        hubs = client.shockers.list_own()
        assert len(hubs) == 1
        assert hubs[0].id == UUID(HUB)
        assert hubs[0].created_on.microsecond == 123456
        shocker = hubs[0].shockers[0]
        assert shocker.id == UUID(SHOCKER)
        assert shocker.model is ShockerModelType.CAIXIANLIN
        assert shocker.permissions is not None and shocker.permissions.live
        assert shocker.limits is not None and shocker.limits.intensity == 50

    def test_list_shared_is_typed(self):
        payload = {
            "data": [
                {
                    "id": USER,
                    "name": "Owner",
                    "image": "https://img",
                    "devices": [
                        {
                            "id": HUB,
                            "name": "Their Hub",
                            "shockers": [
                                {
                                    "id": SHOCKER,
                                    "name": "Arm",
                                    "isPaused": True,
                                    "permissions": {"vibrate": True, "sound": False, "shock": False},
                                    "limits": {"intensity": None, "duration": 5000},
                                }
                            ],
                        }
                    ],
                }
            ]
        }
        client, _ = sync_client({("GET", "/1/shockers/shared"): httpx.Response(200, json=payload)})
        owners = client.shockers.list_shared()
        shocker = owners[0].devices[0].shockers[0]
        assert owners[0].name == "Owner"
        assert shocker.is_paused
        assert shocker.limits.duration == 5000

    def test_control_body(self):
        client, rec = sync_client({("POST", "/2/shockers/control"): httpx.Response(200, json={"message": "ok"})})
        result = client.shockers.control(
            [
                Control(id=SHOCKER, type=ControlType.VIBRATE, intensity=25, duration=1000),
                Control(id=SHOCKER, type="shock", intensity=5, duration=300, exclusive=True),
            ],
            custom_name="Bot",
        )
        assert result is None
        assert rec.last_json() == {
            "shocks": [
                {"id": SHOCKER, "type": "Vibrate", "intensity": 25, "duration": 1000, "exclusive": False},
                {"id": SHOCKER, "type": "Shock", "intensity": 5, "duration": 300, "exclusive": True},
            ],
            "customName": "Bot",
        }

    def test_control_accepts_single_control_and_rejects_empty(self):
        client, rec = sync_client({("POST", "/2/shockers/control"): httpx.Response(200, json={})})
        client.shockers.control(Control(id=SHOCKER, type="Sound", intensity=1, duration=300))
        assert len(rec.last_json()["shocks"]) == 1
        with pytest.raises(ValueError):
            client.shockers.control([])

    def test_pause_returns_state(self):
        client, rec = sync_client(
            {("POST", f"/1/shockers/{SHOCKER}/pause"): httpx.Response(200, json={"message": "", "data": True})}
        )
        assert client.shockers.pause(SHOCKER, True) is True
        assert rec.last_json() == {"pause": True}

    def test_gateway_v2(self):
        client, _ = sync_client(
            {
                ("GET", f"/2/devices/{HUB}/lcg"): httpx.Response(
                    200, json={"host": "de1-gateway.openshock.app", "port": 443, "pathPrefix": "", "country": "DE"}
                )
            }
        )
        gateway = client.devices.gateway(HUB)
        assert gateway.ws_url == "wss://de1-gateway.openshock.app"
        assert gateway.country == "DE"

    def test_create_device_returns_uuid_from_plain_text(self):
        client, rec = sync_client({("POST", "/2/devices"): httpx.Response(201, text=HUB)})
        assert client.devices.create("New hub") == UUID(HUB)
        assert rec.last_json() == {"name": "New hub"}

    def test_create_device_returns_uuid_from_json_string(self):
        client, _ = sync_client({("POST", "/2/devices"): httpx.Response(201, json=HUB)})
        assert client.devices.create("New hub") == UUID(HUB)

    def test_get_device_token_optional(self):
        data = {"id": HUB, "name": "Hub", "createdOn": "2024-06-01T12:00:00Z", "token": None}
        client, _ = sync_client({("GET", f"/1/devices/{HUB}"): httpx.Response(200, json={"data": data})})
        assert client.devices.get(HUB).token is None

    def test_pair_code_is_string(self):
        client, _ = sync_client({("GET", f"/1/devices/{HUB}/pair"): httpx.Response(200, json={"data": "123456"})})
        assert client.devices.pair_code(HUB) == "123456"

    def test_create_token(self):
        created = {
            "id": USER,
            "name": "bot",
            "token": "secret",
            "createdAt": "2024-06-01T12:00:00Z",
            "validUntil": None,
            "lastUsed": "2024-06-01T12:00:00Z",
            "permissions": ["shockers.use", "something.new"],
        }
        client, rec = sync_client({("POST", "/1/tokens"): httpx.Response(200, json=created)})
        token = client.account.create_token("bot", [PermissionType.SHOCKERS_USE, "shockers.pause"])
        assert token.token == "secret"
        assert token.permissions[0] is PermissionType.SHOCKERS_USE
        assert token.permissions[1] == "something.new" and not token.permissions[1].is_known
        assert rec.last_json() == {"name": "bot", "permissions": ["shockers.use", "shockers.pause"]}

    def test_empty_body_is_ok(self):
        client, _ = sync_client({("DELETE", f"/1/shockers/{SHOCKER}"): httpx.Response(200)})
        assert client.shockers.delete(SHOCKER) is None


class TestErrors:
    @pytest.mark.parametrize(
        ("type_", "status", "expected"),
        [
            ("Shocker.Control.NotFound", 404, ShockerNotFoundOrNoAccess),
            ("Shocker.Control.Paused", 412, ShockerPaused),
            ("Shocker.Control.NoPermission", 403, ShockerNoPermission),
        ],
    )
    def test_control_problems(self, type_, status, expected):
        client, _ = sync_client({("POST", "/2/shockers/control"): problem(type_, status, shockerId=SHOCKER)})
        with pytest.raises(expected) as info:
            client.shockers.control([Control(id=SHOCKER, type="Shock", intensity=1, duration=300)])
        err = info.value
        assert err.shocker_id == UUID(SHOCKER)
        assert err.status_code == status
        assert err.problem_type == type_
        assert err.problem is not None and err.problem.request_id == "req-1"
        assert isinstance(err, OpenShockApiError)

    def test_specific_errors_keep_their_generic_base(self):
        assert issubclass(ShockerNotFoundOrNoAccess, OpenShockNotFound)
        assert issubclass(ShockerNoPermission, OpenShockAuthError)
        assert issubclass(HubOffline, OpenShockNotFound)

    def test_hub_offline(self):
        client, _ = sync_client({("GET", f"/2/devices/{HUB}/lcg"): problem("Device.NotOnline", 404)})
        with pytest.raises(HubOffline):
            client.devices.gateway(HUB)

    def test_token_permission_missing(self):
        client, _ = sync_client(
            {
                ("GET", "/1/devices"): problem(
                    "Authorization.Token.PermissionMissing",
                    403,
                    requiredPermission="devices.edit",
                    grantedPermissions=["shockers.use"],
                )
            }
        )
        with pytest.raises(TokenPermissionMissing) as info:
            client.devices.list()
        assert info.value.required_permission == "devices.edit"
        assert info.value.granted_permissions == ["shockers.use"]

    def test_status_fallbacks(self):
        client, _ = sync_client(
            {
                ("GET", "/1/users/self"): httpx.Response(401, text=""),
                ("GET", "/1/devices"): httpx.Response(404, text="gone"),
                ("GET", "/1/tokens"): httpx.Response(429, text="slow down", headers={"Retry-After": "7"}),
                ("GET", "/1"): httpx.Response(500, text="boom"),
            }
        )
        with pytest.raises(OpenShockAuthError):
            client.account.user_self()
        with pytest.raises(OpenShockNotFound):
            client.devices.list()
        with pytest.raises(OpenShockRateLimited) as info:
            client.account.list_tokens()
        assert info.value.retry_after == 7
        with pytest.raises(OpenShockApiError) as generic:
            client.meta.backend_info()
        assert generic.value.status_code == 500
        assert "boom" in str(generic.value)


class TestAsyncClient:
    async def test_async_matches_sync(self):
        client, rec = async_client({("GET", "/1/shockers/own"): httpx.Response(200, json=OWN_SHOCKERS)})
        async with client:
            hubs = await client.shockers.list_own()
        assert hubs[0].shockers[0].name == "Leg"
        assert rec.last.headers["OpenShockToken"] == "tok"

    async def test_async_errors(self):
        client, _ = async_client(
            {("POST", "/2/shockers/control"): problem("Shocker.Control.Paused", 412, shockerId=SHOCKER)}
        )
        async with client:
            with pytest.raises(ShockerPaused):
                await client.shockers.control([Control(id=SHOCKER, type="Shock", intensity=1, duration=300)])

    def test_sync_and_async_expose_the_same_api(self):
        sync, _ = sync_client({})
        asyn, _ = async_client({})
        for resource in ("meta", "account", "devices", "shockers", "shares", "sessions", "user_shares"):
            sync_methods = {m for m in dir(getattr(sync, resource)) if not m.startswith("_")}
            async_methods = {m for m in dir(getattr(asyn, resource)) if not m.startswith("_")}
            assert sync_methods == async_methods, resource
        sync.close()
