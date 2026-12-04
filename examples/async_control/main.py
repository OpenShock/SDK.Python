"""
Send one command to a shocker and handle the ways the backend can refuse it.

    python main.py <shocker-id> [vibrate|sound|shock] [intensity] [duration-ms]
"""

import asyncio
import os
import sys

from openshock import (
    AsyncOpenShockClient,
    Control,
    ControlType,
    OpenShockApiError,
    ShockerNoPermission,
    ShockerNotFoundOrNoAccess,
    ShockerPaused,
)

APP_NAME = "OpenShock.SDK.Python.Examples"
APP_VERSION = "1.0.0"
BASE_URL = os.environ.get("OPENSHOCK_API_URL", "https://api.openshock.app")
API_TOKEN = os.environ.get("OPENSHOCK_API_TOKEN") or sys.exit(
    "Set OPENSHOCK_API_TOKEN to an API token from https://openshock.app (Settings > API Tokens)."
)


async def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    shocker_id = sys.argv[1]
    control_type = ControlType(sys.argv[2] if len(sys.argv) > 2 else "vibrate")
    intensity = int(sys.argv[3]) if len(sys.argv) > 3 else 25
    duration = int(sys.argv[4]) if len(sys.argv) > 4 else 1000

    async with AsyncOpenShockClient(
        api_token=API_TOKEN, base_url=BASE_URL, app_name=APP_NAME, app_version=APP_VERSION
    ) as client:
        try:
            await client.shockers.control(
                [Control(id=shocker_id, type=control_type, intensity=intensity, duration=duration)],
                custom_name="SDK example",
            )
        except ShockerPaused:
            sys.exit("That shocker is paused.")
        except ShockerNotFoundOrNoAccess:
            sys.exit("That shocker does not exist or is not shared with you.")
        except ShockerNoPermission:
            sys.exit(f"You are not allowed to use {control_type} on that shocker.")
        except OpenShockApiError as exc:
            sys.exit(f"Request failed: {exc}")
        print(f"Sent {control_type} at {intensity}% for {duration} ms")


asyncio.run(main())
