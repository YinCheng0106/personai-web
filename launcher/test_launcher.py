import base64
import json
import unittest
import uuid
from unittest.mock import patch

import database
import jobs
import main
import runtime


class Lifecycle(unittest.TestCase):
    def test_assertion_must_belong_to_connector(self):
        with patch.object(main, "run") as run:
            run.return_value.stdout = (
                'pid 200(caffeinate): [0x1] 00:00:00 PreventUserIdleSystemSleep named: "test"\n'
                "  Details: caffeinate asserting on behalf of '/bin/cloudflared' (pid 1234)\n"
            )
            self.assertTrue(main.sleep_assertion(1234))
            self.assertFalse(main.sleep_assertion(123))
            run.return_value.stdout = ""
            self.assertFalse(main.sleep_assertion(1234))

    def test_public_only_tunnel_environment(self):
        self.assertEqual(runtime.web_env("public")["PERSONAI_PUBLIC_TUNNEL"], "1")
        self.assertEqual(runtime.web_env("local")["PERSONAI_PUBLIC_TUNNEL"], "0")

    def test_ports_origins_and_cookie_scope(self):
        self.assertFalse(set(runtime.PORTS["local"]) & {3000, 8000, 3200, 8200, 3310, 8310})
        for mode in runtime.PORTS:
            env = runtime.web_env(mode)
            self.assertEqual(env["BETTER_AUTH_URL"], env["AUTH_ISSUER"])
            self.assertEqual(env["AUTH_ISSUER"], env["BETTER_AUTH_TRUSTED_ORIGINS"])
            self.assertNotIn("DATABASE_URL", env)
            self.assertEqual(
                env["NEXT_PUBLIC_WS_BASE"], env["NEXT_PUBLIC_API_BASE"].replace("http", "ws", 1)
            )

    def test_reject_demo_token(self):
        def encoded(tid):
            return base64.b64encode(
                json.dumps({"t": tid, "a": "test", "s": "test"}).encode()
            ).decode()

        tid = str(uuid.uuid4())
        self.assertEqual(main.parse_token(encoded(tid)), tid)
        for raw in (encoded(main.DEMO_ID), "invalid", encoded("broken")):
            with self.assertRaises(runtime.Problem):
                main.parse_token(raw)

    def test_ingress_must_end_in_404_and_never_reach_local(self):
        rules = [{"hostname": k[8:], "service": v} for k, v in main.routes().items()]
        valid = rules + [{"service": "http_status:404"}]
        for entries, expected in (
            (valid, True),
            (rules, False),
            (rules + [{"service": "http_status:503"}], False),
            ([rules[0] | {"path": "x"}] + valid[1:], False),
            ([rules[0] | {"service": main.internal("local")[0]}] + valid[1:], False),
        ):
            self.assertEqual(main.ingress_ok({"config": {"ingress": entries}}), expected)

    def test_migration_drift_rejected(self):
        with (
            patch.object(database, "sha", return_value="changed"),
            self.assertRaises(runtime.Problem),
        ):
            database.check_sources()

    def test_foreign_service_not_stopped(self):
        with (
            patch.object(jobs, "job", side_effect=runtime.Problem("foreign")),
            patch.object(jobs, "run") as run,
        ):
            with self.assertRaises(runtime.Problem):
                jobs.stop("api")
            run.assert_not_called()

    def test_public_failure_removes_connector_first(self):
        from contextlib import ExitStack

        with ExitStack() as stack:
            for name in (
                "tunnel_id",
                "run",
                "db.check_sources",
                "read",
                "prepare_api",
                "prepare_web",
                "save",
                "db.ensure",
                "probes",
                "jobs.free",
                "jobs.start",
                "jobs.job",
                "jobs.listener",
                "diagnostics.wait_http",
            ):
                stack.enter_context(patch("main." + name))
            stop = stack.enter_context(patch("main.jobs.stop"))
            stack.enter_context(patch("main.release", return_value={}))
            main.run.return_value.stdout = "postgres (PostgreSQL) 17.11"
            stack.enter_context(patch("main.verify_tunnel", side_effect=runtime.Problem("drift")))
            with self.assertRaises(runtime.Problem):
                main.launch("public", restart=True)
            self.assertEqual(
                [c.args[0] for c in stop.call_args_list][-3:], ["tunnel", "api", "web"]
            )


if __name__ == "__main__":
    unittest.main()
