"""Read-only, anonymous checks for the PersonAI launcher. Python 3.9+."""

from __future__ import annotations

import base64
import binascii
import http.client
import json
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

_LIMIT = 512 * 1024


class _Issue(Exception):
    """Only fixed, safe messages are allowed here. Never echo a response body."""


def _request(url, timeout, headers=None):
    """Connect directly. Do not inherit proxy credentials or follow redirects."""
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise _Issue("請檢查網址格式，僅接受不含帳密和查詢參數的 HTTP(S) 網址。")
    client = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = client(parsed.hostname, parsed.port, timeout=timeout)
    try:
        conn.request(
            "OPTIONS" if headers else "GET",
            parsed.path or "/",
            headers={
                "User-Agent": "PersonAI-Launcher/1.0",
                "Cache-Control": "no-cache",
                **(headers or {}),
            },
        )
        with conn.getresponse() as response:
            status = response.status
            data = response.read(_LIMIT + 1)
            if 300 <= status < 400:
                target = response.getheader("Location", "").lower()
                if "cloudflareaccess.com" in target or "/cdn-cgi/access/" in target:
                    raise _Issue("被導向 Cloudflare Access 登入頁，匿名使用者無法直接開啟。")
                raise _Issue(f"HTTP {status} 重新導向，請核對主機名稱、HTTPS 與路由。")
            if status == 530 or (status >= 500 and b"1033" in data):
                raise _Issue(f"HTTP {status}，請檢查 Cloudflare DNS、Tunnel 路由及連線狀態。")
            if status in (502, 504, 521, 522, 523, 524):
                raise _Issue(f"HTTP {status}，請確認本機服務正常及 Tunnel 指向正確連接埠。")
            if status in (525, 526):
                raise _Issue(f"HTTP {status}，請核對 Tunnel 到來源服務的 TLS 設定。")
            if status in (401, 403) or response.getheader("cf-mitigated") == "challenge":
                raise _Issue(f"HTTP {status}，請檢查存取權限及 Cloudflare Access 或驗證頁。")
            if status == 400 and headers:
                raise _Issue("預檢遭拒，請核對 CORS_ORIGINS、請求方法與允許標頭。")
            if not 200 <= status < 300:
                raise _Issue(f"HTTP {status}，請核對服務路由或程序狀態。")
            if len(data) > _LIMIT:
                raise _Issue("回應過大，請確認路由指向正確的服務。")
            return response.headers, data
    finally:
        conn.close()


def _key_ok(key):
    """Check public key shape, not signatures, key freshness or API reachability."""
    if not isinstance(key, dict) or not isinstance(key.get("kid"), str) or not key["kid"]:
        return False
    if key.get("use", "sig") != "sig" or "d" in key:
        return False

    def material(field):
        value = key.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
            return 0
        try:
            return len(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        except binascii.Error:
            return 0

    alg = key.get("alg")
    if key.get("kty") == "OKP":
        return alg in (None, "EdDSA") and key.get("crv") == "Ed25519" and material("x") == 32
    if key.get("kty") == "EC":
        return (
            alg in (None, "ES256")
            and key.get("crv") == "P-256"
            and material("x") == material("y") == 32
        )
    return (
        key.get("kty") == "RSA"
        and alg in (None, "RS256", "PS256")
        and material("n") >= 256
        and material("e") >= 1
    )


def _check(kind, url, origin, timeout):
    try:
        preflight = (
            {
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,content-type",
            }
            if kind == "CORS"
            else None
        )
        headers, data = _request(url, timeout, preflight)
        if kind == "Web":
            if headers.get_content_type() != "text/html" or b"personai" not in data.lower():
                raise _Issue("未取得 PersonAI 登入頁，請核對前端建置、網域及 Tunnel 路由。")
            detail = "已取得 PersonAI 登入頁。"
        elif kind == "CORS":
            allowed = {
                h.strip().lower()
                for h in headers.get("Access-Control-Allow-Headers", "").split(",")
            }
            methods = {
                m.strip().upper()
                for m in headers.get("Access-Control-Allow-Methods", "").split(",")
            }
            if (
                headers.get("Access-Control-Allow-Origin") != origin
                or "GET" not in methods
                or not {"authorization", "content-type"}.issubset(allowed)
            ):
                raise _Issue("預檢回應不符，請核對 CORS_ORIGINS、GET 和授權標頭。")
            detail = "API 允許目前網頁來源的 GET 與授權標頭。"
        else:
            if headers.get_content_type() != "application/json":
                raise _Issue("預期 JSON，請檢查路由或是否回傳 Cloudflare 驗證頁。")
            value = json.loads(data)
            if not isinstance(value, dict):
                raise _Issue("回應格式錯誤，請核對服務版本。")
            if kind == "JWKS":
                keys = value.get("keys")
                if not isinstance(keys, list) or not any(_key_ok(k) for k in keys):
                    raise _Issue("找不到格式相符的 JWT 公鑰，請檢查 Better Auth 與資料庫遷移。")
                detail = "Better Auth 已提供格式相符的 JWT 公鑰。"
            else:
                if value.get("status") != "success":
                    raise _Issue("伺服器未回報 success，請核對 FastAPI 服務與路由。")
                detail = "FastAPI /server 正常回應。"
        return kind, True, detail
    except _Issue as issue:
        reason = str(issue)
    except socket.gaierror:
        reason = "DNS 解析失敗，請核對主機名稱與 DNS 紀錄。"
    except ssl.SSLError:
        reason = "TLS 連線或憑證驗證失敗，請檢查主機名稱、憑證與系統時間。"
    except TimeoutError:
        reason = "連線逾時，請檢查網路、服務負載與 Tunnel 狀態。"
    except ConnectionRefusedError:
        reason = "連線遭拒，請檢查服務是否已啟動及連接埠對應。"
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        reason = "無法解析回應，請核對服務內容與路由。"
    except (ValueError, OSError, http.client.HTTPException):
        reason = "請求失敗，請檢查網址、服務連線及容器狀態。"
    return kind, False, reason


def probe(
    web_origin: str, api_origin: str, timeout: float = 4, *, browser_origin: str | None = None
) -> list[tuple[str, bool, str]]:
    """Test the web and API routes. Override browser_origin for local checks of public mode."""
    web, api = web_origin.rstrip("/"), api_origin.rstrip("/")
    origin = (browser_origin or web).rstrip("/")
    checks = [
        ("Web", web + "/login"),
        ("JWKS", web + "/api/auth/jwks"),
        ("API", api + "/server"),
        ("CORS", api + "/user/me"),
    ]
    with ThreadPoolExecutor(max_workers=len(checks)) as executor:
        tasks = [executor.submit(_check, kind, url, origin, timeout) for kind, url in checks]
        return [task.result() for task in tasks]


def wait_http(url: str, timeout: float = 30) -> bool:
    """Wait for an HTTP 2xx response. Call probe afterwards for application checks."""
    deadline = time.monotonic() + timeout
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        try:
            _request(url, min(left, 2.0))
            return True
        except (_Issue, ValueError, OSError, http.client.HTTPException):
            time.sleep(max(0, min(0.35, deadline - time.monotonic())))


def compare_jwks(local_origin, public_origin, timeout=4):
    """Detect a public hostname which still points at the previous login service."""

    def key_set(origin):
        _, data = _request(origin + "/api/auth/jwks", timeout)
        value = json.loads(data)
        if not isinstance(value, dict) or not isinstance(value.get("keys"), list):
            return set()
        return {
            (key["kid"], key.get("x", ""), key.get("y", ""), key.get("n", ""))
            for key in value["keys"]
            if _key_ok(key)
        }

    try:
        local = key_set(local_origin)
        published = key_set(public_origin)
        if local and local == published:
            return "路由", True, "本機與公開入口回傳相同的登入公鑰。"
        return "路由", False, "兩側登入公鑰不符。請檢查舊 Tunnel、DNS 和 JWKS 快取。"
    except (_Issue, OSError, http.client.HTTPException, ValueError, TypeError, RecursionError):
        return "路由", False, "無法比對本機與正式入口的登入公鑰。"
