"""Synthetic local checks only. No real PersonAI, Cloudflare or database needed."""

import base64
import json
import socket
import ssl
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import diagnostics


def _encoded(size):
    return base64.urlsafe_b64encode(bytes(size)).decode().rstrip("=")


KEY = {"kty": "OKP", "crv": "Ed25519", "x": _encoded(32), "kid": "example"}


class _Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _handle(self):
        self.server.seen.append((self.command, self.path))
        if self.path in self.server.routes:
            code, headers, body = self.server.routes[self.path]
        elif self.command == "OPTIONS" and self.path == "/user/me":
            if self.headers.get("Origin") != self.server.browser_origin:
                code, headers, body = 400, {}, "denied"
            else:
                code, headers, body = (
                    200,
                    {
                        "Access-Control-Allow-Origin": self.server.browser_origin,
                        "Access-Control-Allow-Methods": "GET, OPTIONS, POST",
                        "Access-Control-Allow-Headers": "Authorization, Content-Type",
                    },
                    "OK",
                )
        else:
            code, headers, body = 404, {}, ""
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode())

    do_GET = do_OPTIONS = _handle


def _json(obj):
    return 200, {"Content-Type": "application/json"}, json.dumps(obj)


class DiagnosticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
        cls.url = "http://127.0.0.1:" + str(cls.server.server_port)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(timeout=2)

    def setUp(self):
        self.server.browser_origin = self.url
        self.server.seen = []
        self.server.routes = {
            "/login": (
                200,
                {"Content-Type": "text/html; charset=utf-8"},
                "<html><title>PersonAI Coach</title></html>",
            ),
            "/server": _json({"status": "success"}),
            "/api/auth/jwks": _json({"keys": [KEY]}),
        }

    def run_checks(self, **kwargs):
        return diagnostics.probe(self.url + "/", self.url + "/", **kwargs)

    def test_anonymous_health(self):
        rows = self.run_checks()
        self.assertEqual([row[0] for row in rows], ["Web", "JWKS", "API", "CORS"])
        self.assertTrue(all(row[1] for row in rows), rows)
        self.assertCountEqual(
            self.server.seen,
            [
                ("GET", "/login"),
                ("GET", "/api/auth/jwks"),
                ("GET", "/server"),
                ("OPTIONS", "/user/me"),
            ],
        )

    def test_public_origin_through_local_ports(self):
        self.server.browser_origin = "https://web.example.org"
        self.assertFalse(self.run_checks()[-1][1])
        self.assertTrue(self.run_checks(browser_origin=self.server.browser_origin)[-1][1])

    def test_cors_missing_header_or_wrong_origin(self):
        for origin in [self.url, "*"]:
            self.server.routes["/user/me"] = (
                200,
                {
                    "Access-Control-Allow-Origin": origin,
                    "Access-Control-Allow-Methods": "GET",
                    "Access-Control-Allow-Headers": "Content-Type"
                    if origin == self.url
                    else "Authorization,Content-Type",
                },
                "OK",
            )
            self.assertFalse(self.run_checks()[-1][1])

    def test_jwks_accepts_supported_public_formats(self):
        for key in [
            KEY,
            {
                "kty": "EC",
                "alg": "ES256",
                "crv": "P-256",
                "kid": "ec",
                "x": _encoded(32),
                "y": _encoded(32),
            },
            {"kty": "RSA", "alg": "RS256", "kid": "rsa", "n": _encoded(256), "e": "AQAB"},
        ]:
            self.server.routes["/api/auth/jwks"] = _json({"keys": [key]})
            self.assertTrue(self.run_checks()[1][1])

    def test_bad_jwks_does_not_expose_response(self):
        for keys in [
            [],
            "not a list",
            [{}],
            [{"kid": "fake"}],
            [dict(KEY, d="private")],
            [dict(KEY, x="garbage")],
            [dict(KEY, use="enc")],
            [dict(KEY, alg="HS256")],
        ]:
            self.server.routes["/api/auth/jwks"] = _json({"keys": keys})
            row = self.run_checks()[1]
            self.assertFalse(row[1], row)
            self.assertNotIn("private", row[2])

    def test_login_redirect_and_tunnel_offline(self):
        self.server.routes["/login"] = (
            302,
            {"Location": "/cdn-cgi/access/login?token=hidden-value"},
            "",
        )
        self.server.routes["/server"] = 530, {}, "Error 1033 hidden-value"
        rows = self.run_checks()
        self.assertFalse(rows[0][1])
        self.assertFalse(rows[2][1])
        self.assertIn("Access", rows[0][2])
        self.assertIn("Tunnel", rows[2][2])
        self.assertNotIn("hidden-value", str(rows))
        self.assertEqual(len(self.server.seen), 4)

    def test_wrong_application(self):
        self.server.routes["/login"] = 200, {"Content-Type": "text/html"}, "other"
        self.server.routes["/server"] = _json({"status": "pending"})
        self.server.routes["/api/auth/jwks"] = 200, {"Content-Type": "application/json"}, "{"
        rows = self.run_checks()
        self.assertEqual([row[1] for row in rows], [False, False, False, True])

    def test_network_failures_without_leaking_messages(self):
        for exc, expected in [
            (socket.gaierror, "DNS"),
            (ssl.SSLError, "TLS"),
            (socket.timeout, "逾時"),
            (ConnectionRefusedError, "拒"),
        ]:
            with patch.object(diagnostics, "_request", side_effect=exc("hidden-value")):
                rows = self.run_checks()
                self.assertTrue(all(not ok and expected in msg for _, ok, msg in rows))
                self.assertNotIn("hidden-value", str(rows))

    def test_wait_http_2xx_only(self):
        self.assertTrue(diagnostics.wait_http(self.url + "/server", 1))
        self.assertFalse(diagnostics.wait_http(self.url + "/missing", 0.1))
        self.server.routes["/server"] = 302, {"Location": "/login"}, ""
        self.assertFalse(diagnostics.wait_http(self.url + "/server", 0.1))
        self.assertFalse(diagnostics.wait_http(self.url + "/server", 0))

    def test_wait_retries_after_startup(self):
        with patch.object(
            diagnostics, "_request", side_effect=[ConnectionRefusedError(), None]
        ) as request:
            self.assertTrue(diagnostics.wait_http(self.url + "/server", 2))
            self.assertEqual(request.call_count, 2)


if __name__ == "__main__":
    unittest.main()


class CompareKeyTests(unittest.TestCase):
    def test_key_set_is_same(self):
        with patch.object(diagnostics, "_request", return_value=({}, json.dumps({"keys": [KEY]}))):
            self.assertTrue(diagnostics.compare_jwks("http://localhost", "https://test.invalid")[1])

    def test_key_set_is_different(self):
        rows = [({}, json.dumps({"keys": [k]})) for k in (KEY, dict(KEY, kid="older"))]
        with patch.object(diagnostics, "_request", side_effect=rows):
            self.assertFalse(
                diagnostics.compare_jwks("http://localhost", "https://test.invalid")[1]
            )
