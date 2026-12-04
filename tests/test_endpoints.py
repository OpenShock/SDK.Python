"""Every REST method, sync and async: hits the right route and parses a realistic response."""

from __future__ import annotations

import inspect
import json
from typing import Any
from uuid import UUID

import httpx
import pytest

from openshock import (
    AsyncOpenShockClient,
    AsyncOpenShockHubClient,
    OpenShockClient,
    OpenShockHubClient,
    OtaUpdateStatus,
    PauseReason,
    ShareInviteShocker,
    ShockerLimits,
    ShockerPermissions,
)

A = "11111111-1111-1111-1111-111111111111"
B = "22222222-2222-2222-2222-222222222222"
NOW = "2024-06-01T12:00:00Z"
PERMS = {"vibrate": True, "sound": True, "shock": True, "live": False}
LIMITS = {"intensity": 50, "duration": 3000}
USER = {"id": A, "name": "user", "image": "https://img"}
SHOCKER = {"id": B, "rfId": 1, "model": "CaiXianlin", "name": "s", "isPaused": False, "createdOn": NOW}
TOKEN = {"id": A, "name": "t", "createdOn": NOW, "validUntil": None, "lastUsed": NOW, "permissions": ["shockers.use"]}
SESSION = {"id": A, "ip": "::1", "userAgent": "ua", "created": NOW, "expires": NOW, "lastUsed": None}
LOG = {
    "id": A,
    "createdOn": NOW,
    "type": "Shock",
    "controlledBy": {**USER, "customName": None},
    "intensity": 1,
    "duration": 300,
    "liveControl": False,
}
SHARE_ITEM = {"id": B, "name": "s", "createdOn": NOW, "permissions": PERMS, "limits": LIMITS, "paused": 0}
USER_SHARE = {**USER, "shares": [SHARE_ITEM]}
INVITE = {
    "id": A,
    "createdAt": NOW,
    "owner": USER,
    "sharedWith": USER,
    "shockers": [{"id": B, "name": "s", "permissions": PERMS, "limits": LIMITS}],
}
PUBLIC_SHARE = {
    "id": A,
    "name": "p",
    "createdOn": NOW,
    "expiresOn": None,
    "author": USER,
    "devices": [{"id": A, "name": "d", "shockers": [{"id": B, "name": "s", "permissions": PERMS, "limits": LIMITS}]}],
}
P = ShockerPermissions(vibrate=True, sound=True, shock=False)
L = ShockerLimits(intensity=10, duration=1000)


def data(value: Any) -> dict[str, Any]:
    return {"message": "", "data": value}


# (resource.method, args, kwargs, HTTP method, path, response body, check(result))
USER_CASES: list[tuple[str, tuple, dict, str, str, Any, Any]] = [
    ("meta.backend_info", (), {}, "GET", "/1", data({
        "version": "1", "commit": "c", "currentTime": NOW, "frontendUrl": "f", "shortLinkUrl": "s",
        "turnstileSiteKey": "k", "isUserAuthenticated": True, "oAuthProviders": ["discord"],
    }), lambda r: r.version == "1"),
    ("meta.online_stats", (), {}, "GET", "/1/public/stats",
     data({"devicesOnline": 4}), lambda r: r.devices_online == 4),
    ("account.user_self", (), {}, "GET", "/1/users/self",
     data({**USER, "email": "e", "roles": ["Admin"], "rank": "Admin"}), lambda r: r.roles == ["Admin"]),
    ("account.token_self", (), {}, "GET", "/1/tokens/self", TOKEN, lambda r: r.name == "t"),
    ("account.list_tokens", (), {}, "GET", "/1/tokens", [TOKEN], lambda r: len(r) == 1),
    ("account.get_token", (A,), {}, "GET", f"/1/tokens/{A}", TOKEN, lambda r: r.id == UUID(A)),
    ("account.edit_token", (A,), {"name": "n"}, "PATCH", f"/1/tokens/{A}", None, lambda r: r is None),
    ("account.revoke_token", (A,), {}, "DELETE", f"/1/tokens/{A}", None, lambda r: r is None),
    ("devices.list", (), {}, "GET", "/1/devices",
     data([{"id": A, "name": "d", "createdOn": NOW}]), lambda r: r[0].name == "d"),
    ("devices.edit", (A,), {"name": "n"}, "PATCH", f"/1/devices/{A}", None, lambda r: r is None),
    ("devices.delete", (A,), {}, "DELETE", f"/1/devices/{A}", None, lambda r: r is None),
    ("devices.regenerate_token", (A,), {}, "PUT", f"/1/devices/{A}", "newtoken", lambda r: r == "newtoken"),
    ("devices.shockers", (A,), {}, "GET", f"/1/devices/{A}/shockers", data([SHOCKER]), lambda r: r[0].rf_id == 1),
    ("devices.lcg_info", (A,), {}, "GET", f"/1/devices/{A}/lcg",
     data({"gateway": "gw", "country": "DE"}), lambda r: r.gateway == "gw"),
    ("devices.ota_history", (A,), {}, "GET", f"/1/devices/{A}/ota",
     data([{"id": 1, "startedAt": NOW, "status": "Finished", "version": "1.0.0", "message": None}]),
     lambda r: r[0].status is OtaUpdateStatus.FINISHED),
    ("shockers.get", (B,), {}, "GET", f"/1/shockers/{B}",
     data({**SHOCKER, "device": A, "permissions": PERMS, "limits": LIMITS}), lambda r: r.device == UUID(A)),
    ("shockers.register", (), {"name": "s", "rf_id": 1, "device": A, "model": "caixianlin"},
     "POST", "/1/shockers", data(B), lambda r: r == UUID(B)),
    ("shockers.edit", (B,), {"name": "n", "rf_id": 2, "device": A, "model": "PetTrainer"},
     "PATCH", f"/1/shockers/{B}", None, lambda r: r is None),
    ("shockers.logs", (B,), {"limit": 5}, "GET", f"/1/shockers/{B}/logs", data([LOG]), lambda r: r[0].type == "Shock"),
    ("shockers.all_logs", (), {}, "GET", "/1/shockers/logs",
     data([{**LOG, "hubId": A, "hubName": "h", "shockerId": B, "shockerName": "s"}]),
     lambda r: r[0].hub_name == "h" and r[0].shocker_id == UUID(B)),
    ("shockers.get_shares", (B,), {}, "GET", f"/1/shockers/{B}/shares",
     data([{"sharedWith": USER, "createdOn": NOW, "permissions": PERMS, "limits": LIMITS, "paused": False}]),
     lambda r: r[0].shared_with.name == "user"),
    ("shockers.create_share_code", (B,), {"permissions": P, "limits": L},
     "POST", f"/1/shockers/{B}/shares", data(A), lambda r: r == UUID(A)),
    ("shockers.list_share_codes", (B,), {}, "GET", f"/1/shockers/{B}/shareCodes",
     data([{"id": A, "createdOn": NOW}]), lambda r: r[0].id == UUID(A)),
    ("shockers.update_share", (B, A), {"permissions": P, "limits": L},
     "PATCH", f"/1/shockers/{B}/shares/{A}", None, lambda r: r is None),
    ("shockers.remove_share", (B, A), {}, "DELETE", f"/1/shockers/{B}/shares/{A}", None, lambda r: r is None),
    ("shockers.pause_share", (B, A, True), {}, "POST", f"/1/shockers/{B}/shares/{A}/pause",
     data(True), lambda r: r is True),
    ("shares.list_public", (), {}, "GET", "/1/shares/links",
     data([{"id": A, "name": "p", "createdOn": NOW, "expiresOn": None}]), lambda r: r[0].name == "p"),
    ("shares.create_public", ("p",), {"expires_on": NOW}, "POST", "/1/shares/links", data(A), lambda r: r == UUID(A)),
    ("shares.delete_public", (A,), {}, "DELETE", f"/1/shares/links/{A}", data(None), lambda r: r is None),
    ("shares.public_get", (A,), {}, "GET", f"/1/public/shares/links/{A}",
     data(PUBLIC_SHARE), lambda r: r.devices[0].shockers[0].paused is PauseReason.NONE),
    ("shares.add_shocker", (A, B), {}, "POST", f"/1/shares/links/{A}/{B}", data(None), lambda r: r is None),
    ("shares.edit_shocker", (A, B), {"permissions": P, "limits": L, "cooldown": 5},
     "PATCH", f"/1/shares/links/{A}/{B}", data(None), lambda r: r is None),
    ("shares.remove_shocker", (A, B), {}, "DELETE", f"/1/shares/links/{A}/{B}", data(None), lambda r: r is None),
    ("shares.pause_shocker", (A, B, True), {}, "POST", f"/1/shares/links/{A}/{B}/pause",
     data(4), lambda r: r is PauseReason.PUBLIC_SHARE),
    ("shares.link_code", (A,), {}, "POST", f"/1/shares/code/{A}", data(None), lambda r: r is None),
    ("shares.delete_code", (A,), {}, "DELETE", f"/1/shares/code/{A}", data(None), lambda r: r is None),
    ("sessions.list", (), {}, "GET", "/1/sessions", [SESSION], lambda r: r[0].ip == "::1"),
    ("sessions.get_current", (), {}, "GET", "/1/sessions/self", SESSION, lambda r: r.user_agent == "ua"),
    ("sessions.delete", (A,), {}, "DELETE", f"/1/sessions/{A}", None, lambda r: r is None),
    ("user_shares.get", (), {}, "GET", "/2/shares/user",
     {"outgoing": [USER_SHARE], "incoming": []}, lambda r: r.outgoing[0].shares[0].limits.intensity == 50),
    ("user_shares.create_invite", ([ShareInviteShocker(permissions=P, limits=L, id=UUID(B))],), {"user": A},
     "POST", "/2/shares/user/invites", A, lambda r: r == UUID(A)),
    ("user_shares.list_outgoing_invites", (), {}, "GET", "/2/shares/user/invites/outgoing",
     [INVITE], lambda r: r[0].owner.name == "user"),
    ("user_shares.list_incoming_invites", (), {}, "GET", "/2/shares/user/invites/incoming",
     [INVITE], lambda r: r[0].shockers[0].id == UUID(B)),
    ("user_shares.accept_invite", (A,), {}, "POST", f"/2/shares/user/invites/incoming/{A}",
     USER_SHARE, lambda r: r.name == "user"),
    ("user_shares.delete_outgoing_invite", (A,), {}, "DELETE", f"/2/shares/user/invites/outgoing/{A}",
     None, lambda r: r is None),
    ("user_shares.deny_incoming_invite", (A,), {}, "DELETE", f"/2/shares/user/invites/incoming/{A}",
     None, lambda r: r is None),
    ("user_shares.bulk_pause_shockers", (A, [B], True), {}, "POST", f"/2/shares/user/{A}/shockers/pause",
     {"affectedRecords": 1, "pauseStates": {B: 2}},
     lambda r: r.affected_records == 1 and r.pause_states[UUID(B)] is PauseReason.USER_SHARE),
    ("user_shares.bulk_remove_shockers", (A, [B]), {}, "DELETE", f"/2/shares/user/{A}/shockers",
     {"affectedRecords": 3}, lambda r: r == 3),
    ("user_shares.bulk_update_shockers", (A, [B]), {"permissions": P, "limits": L},
     "PATCH", f"/2/shares/user/{A}/shockers", None, lambda r: r is None),
]  # fmt: skip

HUB_CASES: list[tuple[str, tuple, dict, str, str, Any, Any]] = [
    ("hub.self_info", (), {}, "GET", "/1/device/self",
     data({"id": A, "name": "d", "shockers": [{"id": B, "rfId": 1, "model": "CaiXianlin"}]}),
     lambda r: r.shockers[0].id == UUID(B)),
    ("hub.assign_lcg", (), {"version": 2}, "GET", "/2/device/assignLCG",
     {"host": "gw", "port": 443, "path": "/2/ws/hub", "country": "DE"}, lambda r: r.host == "gw"),
    ("hub.pair", ("123456",), {}, "GET", "/1/device/pair/123456", data("devicetoken"), lambda r: r == "devicetoken"),
    ("meta.online_stats", (), {}, "GET", "/1/public/stats",
     data({"devicesOnline": 4}), lambda r: r.devices_online == 4),
]  # fmt: skip


def _transport(seen: list[httpx.Request], body: Any) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if body is None:
            return httpx.Response(200)
        return httpx.Response(200, content=json.dumps(body), headers={"Content-Type": "application/json"})

    return httpx.MockTransport(handler)


def _method(client: Any, name: str) -> Any:
    resource, method = name.split(".")
    return getattr(getattr(client, resource), method)


CASES = [(OpenShockClient, AsyncOpenShockClient, "api_token", c) for c in USER_CASES] + [
    (OpenShockHubClient, AsyncOpenShockHubClient, "hub_token", c) for c in HUB_CASES
]
IDS = [c[3][0] for c in CASES]


@pytest.mark.parametrize(("sync_cls", "async_cls", "token_arg", "case"), CASES, ids=IDS)
async def test_endpoint(sync_cls, async_cls, token_arg, case):
    name, args, kwargs, http_method, path, body, check = case

    seen: list[httpx.Request] = []
    with sync_cls(**{token_arg: "tok"}, transport=_transport(seen, body)) as client:
        assert check(_method(client, name)(*args, **kwargs)), "sync result"
    assert (seen[0].method, seen[0].url.path) == (http_method, path)

    seen_async: list[httpx.Request] = []
    async with async_cls(**{token_arg: "tok"}, transport=_transport(seen_async, body)) as aclient:
        assert check(await _method(aclient, name)(*args, **kwargs)), "async result"
    assert (seen_async[0].method, seen_async[0].url.path) == (http_method, path)
    assert seen_async[0].content == seen[0].content


def test_every_public_method_is_covered():
    """Fails when a resource method is added without a case above (or in test_rest.py)."""
    covered = {c[0] for c in USER_CASES + HUB_CASES} | {
        "shockers.list_own",
        "shockers.list_shared",
        "shockers.control",
        "shockers.pause",
        "shockers.delete",
        "devices.gateway",
        "devices.create",
        "devices.get",
        "devices.pair_code",
        "account.create_token",
    }
    actual = set()
    for client in (OpenShockClient(api_token="t"), OpenShockHubClient(hub_token="t")):
        for resource_name, resource in vars(client).items():
            if resource_name.startswith("_"):
                continue
            for method_name, _ in inspect.getmembers(resource, inspect.ismethod):
                if not method_name.startswith("_"):
                    actual.add(f"{resource_name}.{method_name}")
        client.close()
    assert actual - covered == set()
