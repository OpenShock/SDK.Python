"""List your hubs and shockers, and the shockers other people shared with you."""

import os
import sys

from openshock import OpenShockClient

APP_NAME = "OpenShock.SDK.Python.Examples"
APP_VERSION = "1.0.0"
BASE_URL = os.environ.get("OPENSHOCK_API_URL", "https://api.openshock.app")
API_TOKEN = os.environ.get("OPENSHOCK_API_TOKEN") or sys.exit(
    "Set OPENSHOCK_API_TOKEN to an API token from https://openshock.app (Settings > API Tokens)."
)

with OpenShockClient(api_token=API_TOKEN, base_url=BASE_URL, app_name=APP_NAME, app_version=APP_VERSION) as client:
    info = client.meta.backend_info()
    me = client.account.user_self()
    print(f"OpenShock {info.version}, signed in as {me.name}\n")

    print("Own:")
    for hub in client.shockers.list_own():
        print(f"  {hub.name}  ({hub.id})")
        for shocker in hub.shockers:
            paused = "  [paused]" if shocker.is_paused else ""
            print(f"    {shocker.name}  {shocker.model}  ({shocker.id}){paused}")

    print("\nShared with me:")
    for owner in client.shockers.list_shared():
        for shared_hub in owner.devices:
            for shared in shared_hub.shockers:
                limit = shared.limits.intensity if shared.limits.intensity is not None else 100
                print(f"  {owner.name} / {shared_hub.name} / {shared.name}  max {limit}%  ({shared.id})")
