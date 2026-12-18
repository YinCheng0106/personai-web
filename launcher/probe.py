"""Anonymous negative controls. Do not send actual credentials to unknown origins."""

import sys

import httpx
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

api, origin = sys.argv[1:]
with httpx.Client(timeout=3, trust_env=False) as client:
    if client.get(api + "/user/me", headers={"Authorization": "Bearer invalid"}).status_code != 401:
        sys.exit(1)
try:
    with connect(
        api.replace("http", "ws", 1) + "/ws/analyze/squat",
        origin=origin,
        subprotocols=["personai.v1", "invalid"],
        proxy=None,
        open_timeout=4,
        close_timeout=1,
    ):
        sys.exit(1)
except InvalidStatus as error:
    sys.exit(0 if error.response.status_code == 403 else 1)
