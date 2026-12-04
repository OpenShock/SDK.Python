"""The preconfigured clients driving generated operations: headers, sync/async, error mapping."""

import json
from uuid import UUID

import httpx2
import pytest

from openshock import (
    HubOffline,
    OpenShockApiError,
    OpenShockAuthError,
    OpenShockClient,
    OpenShockHubClient,
    OpenShockNotFound,
    OpenShockRateLimited,
    ShockerNoPermission,
    ShockerNotFoundOrNoAccess,
    ShockerPaused,
    TokenPermissionMissing,
    unwrap,
)
from openshock._core import build_user_agent
from openshock.exceptions import redact_url
from openshock.rest.api.hub_endpoints import device_get_self, device_pair
from openshock.rest.api.hub_management import devices_get_live_control_gateway_info_v2, devices_list_devices
from openshock.rest.api.shockers import shocker_list_shockers, shocker_send_control
from openshock.rest.client import AuthenticatedClient
from openshock.rest.models import Control, ControlRequest, ControlType, OpenShockProblem, ShockerModelType

HUB = "11111111-1111-1111-1111-111111111111"
SHOCKER = "22222222-2222-2222-2222-222222222222"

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
                    "permissions": {"vibrate": True, "sound": True, "shock": True},
                    "limits": {"intensity": None, "duration": None},
                    "createdOn": "2024-06-01T12:00:00Z",
                    "somethingNewer": {"than": "the spec"},
                }
            ],
        }
    ],
}
CONTROL = ControlRequest(
    shocks=[Control(id=UUID(SHOCKER), type_=ControlType.VIBRATE, intensity=25, duration=1000)],
    custom_name="Bot",
)


def problem(type_: str, status: int, **extra) -> httpx2.Response:
    body = {"type": type_, "title": "Nope", "status": status, "requestId": "req-1", **extra}
    return httpx2.Response(status, json=body, headers={"Content-Type": "application/problem+json"})


def client_for(response: httpx2.Response, cls=OpenShockClient, **kwargs):
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return response

    return cls("tok", httpx_args={"transport": httpx2.MockTransport(handler)}, **kwargs), seen


class TestPresets:
    def test_api_token_header_and_user_agent(self):
        client, seen = client_for(httpx2.Response(200, json=OWN_SHOCKERS), app_name="MyApp", app_version="1.2.3")
        with client:
            shocker_list_shockers.sync(client=client)
        assert seen[0].headers["OpenShockToken"] == "tok"
        assert "Authorization" not in seen[0].headers
        ua = seen[0].headers["User-Agent"]
        assert ua.startswith("OpenShock.SDK.Python/") and "MyApp 1.2.3" in ua and "httpx2" in ua
        assert seen[0].url == "https://api.openshock.app/1/shockers/own"

    def test_hub_client_uses_device_token(self):
        body = {
            "message": "",
            "data": {
                "id": HUB,
                "name": "d",
                "shockers": [{"id": SHOCKER, "rfId": 1, "model": "CaiXianlin"}],
            },
        }
        client, seen = client_for(httpx2.Response(200, json=body), cls=OpenShockHubClient)
        with client:
            me = unwrap(device_get_self.sync(client=client))
        assert seen[0].headers["DeviceToken"] == "tok"
        assert me.data.shockers[0].id == UUID(SHOCKER)

    def test_custom_base_url(self):
        client, seen = client_for(httpx2.Response(200, json=OWN_SHOCKERS), base_url="https://api.example.org/")
        with client:
            shocker_list_shockers.sync(client=client)
        assert seen[0].url == "https://api.example.org/1/shockers/own"
        assert client.base_url == "https://api.example.org"

    def test_token_is_required(self):
        with pytest.raises(ValueError):
            OpenShockClient()
        with pytest.raises(ValueError):
            OpenShockHubClient("")

    def test_generated_with_helpers_keep_the_preset(self):
        client = OpenShockClient("tok", app_name="MyApp", app_version="1.0")
        derived = client.with_headers({"X-Extra": "1"})
        assert isinstance(derived, OpenShockClient)
        assert derived.auth_headers == {"OpenShockToken": "tok"}
        http = derived.get_httpx_client()
        assert http.headers["X-Extra"] == "1" and "MyApp 1.0" in http.headers["User-Agent"]
        assert http.headers["OpenShockToken"] == "tok"
        http.close()

    def test_is_a_generated_client(self):
        assert isinstance(OpenShockClient("tok"), AuthenticatedClient)


class TestCalls:
    def test_sync_call_parses_models(self):
        client, _ = client_for(httpx2.Response(200, json=OWN_SHOCKERS))
        with client:
            hubs = unwrap(shocker_list_shockers.sync(client=client)).data
        shocker = hubs[0].shockers[0]
        assert hubs[0].id == UUID(HUB)
        assert hubs[0].created_on.microsecond == 123456
        assert shocker.model is ShockerModelType.CAIXIANLIN
        assert shocker.rf_id == 1234 and not shocker.is_paused
        # Fields the backend added after this client was generated are kept, not dropped.
        assert shocker["somethingNewer"] == {"than": "the spec"}

    async def test_async_call_parses_models(self):
        client, seen = client_for(httpx2.Response(200, json=OWN_SHOCKERS))
        async with client:
            hubs = unwrap(await shocker_list_shockers.asyncio(client=client)).data
        assert hubs[0].shockers[0].name == "Leg"
        assert seen[0].headers["OpenShockToken"] == "tok"

    def test_request_body(self):
        client, seen = client_for(httpx2.Response(200, json={"message": "ok"}))
        with client:
            shocker_send_control.sync(client=client, body=CONTROL)
        assert seen[0].method == "POST" and seen[0].url.path == "/2/shockers/control"
        assert seen[0].headers["Content-Type"] == "application/json"
        assert json.loads(seen[0].content) == {
            "shocks": [{"id": SHOCKER, "type": "Vibrate", "intensity": 25, "duration": 1000}],
            "customName": "Bot",
        }

    def test_detailed_variant_and_unwrap(self):
        gateway = {"host": "gw.example", "port": 443, "pathPrefix": "", "country": "DE"}
        client, _ = client_for(httpx2.Response(200, json=gateway))
        with client:
            response = devices_get_live_control_gateway_info_v2.sync_detailed(UUID(HUB), client=client)
        assert response.status_code == 200
        assert unwrap(response).host == "gw.example"


class TestErrors:
    @pytest.mark.parametrize(
        ("type_", "status", "expected"),
        [
            ("Shocker.Control.NotFound", 404, ShockerNotFoundOrNoAccess),
            ("Shocker.Control.Paused", 412, ShockerPaused),
            ("Shocker.Control.NoPermission", 403, ShockerNoPermission),
        ],
    )
    def test_control_problems_raise(self, type_, status, expected):
        client, _ = client_for(problem(type_, status, shockerId=SHOCKER))
        with client, pytest.raises(expected) as info:
            shocker_send_control.sync(client=client, body=CONTROL)
        err = info.value
        assert err.shocker_id == UUID(SHOCKER)
        assert err.status_code == status and err.problem_type == type_
        assert err.problem is not None and err.problem.request_id == "req-1"
        assert "POST https://api.openshock.app/2/shockers/control" in str(err)

    async def test_async_errors_raise_too(self):
        client, _ = client_for(problem("Shocker.Control.Paused", 412, shockerId=SHOCKER))
        async with client:
            with pytest.raises(ShockerPaused):
                await shocker_send_control.asyncio(client=client, body=CONTROL)
            with pytest.raises(ShockerPaused):
                await shocker_send_control.asyncio_detailed(client=client, body=CONTROL)

    def test_hub_offline(self):
        client, _ = client_for(problem("Device.NotOnline", 404))
        with client, pytest.raises(HubOffline):
            devices_get_live_control_gateway_info_v2.sync(UUID(HUB), client=client)

    def test_token_permission_missing(self):
        response = problem(
            "Authorization.Token.PermissionMissing",
            403,
            requiredPermission="devices.edit",
            grantedPermissions=["shockers.use"],
        )
        client, _ = client_for(response)
        with client, pytest.raises(TokenPermissionMissing) as info:
            devices_list_devices.sync(client=client)
        assert info.value.required_permission == "devices.edit"
        assert info.value.granted_permissions == ["shockers.use"]

    @pytest.mark.parametrize(
        ("response", "expected"),
        [
            (httpx2.Response(401, text=""), OpenShockAuthError),
            (httpx2.Response(404, text="gone"), OpenShockNotFound),
            (httpx2.Response(429, text="slow down", headers={"Retry-After": "7"}), OpenShockRateLimited),
            (httpx2.Response(500, text="boom"), OpenShockApiError),
        ],
    )
    def test_undocumented_statuses_raise_by_status(self, response, expected):
        client, _ = client_for(response)
        with client, pytest.raises(expected) as info:
            shocker_list_shockers.sync(client=client)
        assert info.value.status_code == response.status_code
        if expected is OpenShockRateLimited:
            assert info.value.retry_after == 7

    def test_specific_errors_keep_their_generic_base(self):
        assert issubclass(ShockerNotFoundOrNoAccess, OpenShockNotFound)
        assert issubclass(ShockerNoPermission, OpenShockAuthError)
        assert issubclass(HubOffline, OpenShockNotFound)
        assert issubclass(OpenShockAuthError, OpenShockApiError)

    def test_raise_on_error_can_be_turned_off(self):
        client, _ = client_for(problem("Shocker.Control.Paused", 412, shockerId=SHOCKER), raise_on_error=False)
        with client:
            result = shocker_send_control.sync(client=client, body=CONTROL)
            assert isinstance(result, OpenShockProblem) and result.type_ == "Shocker.Control.Paused"
            # unwrap turns a returned problem into the same typed error.
            with pytest.raises(ShockerPaused) as info:
                unwrap(result)
            assert info.value.shocker_id == UUID(SHOCKER)
            with pytest.raises(ShockerPaused):
                unwrap(shocker_send_control.sync_detailed(client=client, body=CONTROL))


class TestErrorDetails:
    def test_malformed_problem_status_falls_back_to_the_http_status(self):
        body = {"title": "Unavailable", "status": "unknown"}
        client, _ = client_for(httpx2.Response(503, json=body))
        with client, pytest.raises(OpenShockApiError) as info:
            shocker_list_shockers.sync(client=client)
        assert info.value.status_code == 503
        assert info.value.problem is not None and info.value.problem.status == 503

    def test_credentials_in_the_path_are_not_put_into_messages(self):
        client, seen = client_for(httpx2.Response(401, text=""), cls=OpenShockHubClient)
        with client, pytest.raises(OpenShockAuthError) as info:
            device_pair.sync(client=client, pair_code="123456")
        assert seen[0].url.path == "/1/device/pair/123456"
        assert "123456" not in str(info.value)
        assert "GET https://api.openshock.app/1/device/pair/***" in str(info.value)

    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            (
                "https://x/1/account/password-reset/abc/s3cret/complete",
                "https://x/1/account/password-reset/abc/***/complete",
            ),
            ("https://x/1/shares/code/abc", "https://x/1/shares/code/***"),
            ("https://x/1/shockers/own?token=abc", "https://x/1/shockers/own"),
            ("https://x/2/shockers/control", "https://x/2/shockers/control"),
        ],
    )
    def test_redact_url(self, url, expected):
        assert redact_url(url) == expected

    def test_user_agent_is_ascii(self):
        client = OpenShockClient("tok", app_name="Café Ünïcode", app_version="1.0β")
        agent = client.get_httpx_client().headers["User-Agent"]
        assert agent.isascii() and "Caf ncode 1.0" in agent
        assert "MyApp 1.2" in build_user_agent(app_name="MyApp", app_version="1.2")
