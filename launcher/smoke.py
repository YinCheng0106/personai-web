"""Opt-in real integration test. Creates two synthetic accounts and one record."""

import json
import secrets
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import httpx
import jwt
from websockets.sync.client import connect

sys.path.insert(0, str(Path(__file__).resolve().parent))
import main
from runtime import ORIGINS, ROOT, read


def check(value, label):
    if not value:
        raise RuntimeError(label)
    print("PASS", label, flush=True)


def message(ws, kind):
    for _ in range(10):
        value = json.loads(ws.recv(timeout=68))
        if value["type"] == kind:
            return value
    raise RuntimeError(kind)


def smoke(mode):
    check(read(ROOT / "mode.json")["mode"] == mode, "selected mode")
    main.check_running(mode)
    web, api = ORIGINS[mode]
    ws = api.replace("http", "ws", 1)
    with ExitStack() as stack:

        def open_ws(path, token):
            return stack.enter_context(
                connect(
                    ws + path,
                    origin=web,
                    proxy=None,
                    subprotocols=["personai.v1", token],
                    open_timeout=8,
                    close_timeout=4,
                )
            )

        users = []
        for _ in range(2):
            browser = stack.enter_context(
                httpx.Client(
                    base_url=web + "/api/auth/",
                    headers={"Origin": web},
                    trust_env=False,
                    timeout=10,
                )
            )
            credentials = {
                "email": secrets.token_hex(10) + "@personai.test",
                "password": secrets.token_urlsafe(32),
            }
            register = browser.post("sign-up/email", json=credentials | {"name": "QA"})
            check(register.status_code == 200, f"register HTTP {register.status_code}")
            check(
                browser.post("sign-out", json={}).is_success
                and browser.get("get-session").json() is None,
                "sign out / session cleared",
            )
            login = browser.post("sign-in/email", json=credentials)
            check(login.is_success, f"password login HTTP {login.status_code}")
            token = browser.get("token").json()["token"]
            jwks = browser.get("jwks")
            check(jwks.is_success, f"JWKS HTTP {jwks.status_code}")
            kid = jwt.get_unverified_header(token)["kid"]
            key = next(k for k in jwt.PyJWKSet.from_dict(jwks.json()).keys if k.key_id == kid)
            payload = jwt.decode(
                token, key.key, algorithms=["EdDSA"], issuer=web, audience="personai-api"
            )
            client = stack.enter_context(
                httpx.Client(
                    base_url=api,
                    trust_env=False,
                    timeout=10,
                    headers={"Authorization": "Bearer " + token, "Origin": web},
                )
            )
            check(
                client.get("/user/me").json()["id"] == payload["sub"] == login.json()["user"]["id"],
                "JWT signature / iss / aud / REST identity",
            )
            users.append((browser, client, token))
        with open_ws("/ws/analyze/squat", users[0][2]) as analysis:
            analysis.send(
                json.dumps(
                    {"frame_id": 1, "keypoints": [{"x": 0.5, "y": 0.5, "visibility": 0.8}] * 33}
                )
            )
            result = json.loads(analysis.recv(timeout=5))
            check(result["frame_id"] == 1 and "rep_count" in result, "Analyze landmarks")
            analysis.send('{"action":"reset"}')
            check(json.loads(analysis.recv(timeout=5))["status"] == "ok", "Analyze reset")
        a, b = [u[1] for u in users]
        record = a.post(
            "/wk/me/record", json={"exercise_type": "squat", "reps": 1, "duration_sec": 8}
        )
        check(
            record.status_code == 201 and a.get("/wk/me").json()[0]["id"] == record.json()["id"],
            "workout write / read",
        )
        check(
            b.get("/wk/me", params={"user_id": record.json()["user_id"]}).json() == [],
            "user isolation",
        )
        path = f"/ws/pk?room={secrets.randbelow(10000):04}&exercise_type=squat"
        players = [open_ws(path, user[2]) for user in users]
        for player in players:
            player.send('{"type":"READY","ready":true}')
        started = time.monotonic()
        check(
            all(message(p, "GAME_START")["countdown_seconds"] == 10 for p in players),
            "PK countdown",
        )
        check(all(message(p, "GAME_BEGIN")["duration_seconds"] == 60 for p in players), "PK begin")
        players[0].send('{"type":"SCORE_UPDATE","score":1}')
        check(message(players[1], "OPPONENT_SCORE")["score"] == 1, "PK opponent score")
        results = [message(p, "GAME_END")["result"] for p in players]
        check(results == ["win", "lose"], f"PK end {time.monotonic() - started:.1f}s")
        for browser, _, _ in users:
            check(browser.post("sign-out", json={}).is_success, "logout")


if __name__ == "__main__":
    try:
        smoke(sys.argv[1])
    except Exception as exc:  # noqa: BLE001 - never print HTTP bodies or credentials
        print(
            "FAIL",
            type(exc).__name__,
            "line",
            __import__("traceback").extract_tb(exc.__traceback__)[-1].lineno,
        )
        sys.exit(1)
