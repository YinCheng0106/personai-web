"""Mac-local production service lifecycle."""

import argparse
import base64
import fcntl
import getpass
import hashlib
import json
import os
import re
import signal
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import database as db
import diagnostics
import jobs
from runtime import (
    API,
    BASE,
    BUN,
    CF,
    HERE,
    HOST,
    NODE,
    ORIGINS,
    PG,
    PORTS,
    ROOT,
    WEB,
    Problem,
    artifact,
    cached,
    event,
    prepare_api,
    prepare_web,
    private,
    read,
    require,
    run,
    save,
    sha,
    venv,
    web_env,
)

STATE = ROOT / "mode.json"
TOKEN = ROOT / "tunnel.token"
FAILURE = ROOT / "failure.json"
METRICS = 49317
DEMO_ID = "507bcbf9-199b-4dc6-9b1b-ee54709afb5b"


def tunnel_id():
    require(TOKEN.is_file(), "缺正式專用 Tunnel token，請先核准路由並依文件設定")
    private(TOKEN)
    tid = parse_token(TOKEN.read_text().strip())
    require(
        read(ROOT / "approved.json") == {"tunnel": tid, "routes": routes()},
        "尚未核准這條 Tunnel 與正式路由，請核對 approved.json",
    )
    return tid


def parse_token(raw):
    try:
        info = json.loads(
            base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)
        )
        tid = str(uuid.UUID(info["t"]))
        require(
            info["a"]
            and info["s"]
            and tid not in (DEMO_ID, "4edfeb70-c4ad-4f14-b358-624c4af981c3"),
            "拒絕舊展示或空白 Tunnel",
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        raise Problem("正式 Named Tunnel token 格式錯誤") from None
    return tid


def install_token(value, expected_id):
    tokens = re.findall(r"[a-zA-Z0-9_+/=-]{100,}", value)
    require(len(tokens) == 1 and parse_token(tokens[0]) == expected_id, "請核對專用 Tunnel ID")
    with TOKEN.open("x") as out:
        out.write(tokens[0])
    private(TOKEN)


def setup():
    # A local opt-in only. This never manages Cloudflare resources.
    require(sys.stdin.isatty(), "請在本機互動式終端機執行 setup")
    print("請先在 Cloudflare 確認專用 Tunnel、以下兩條路由與最後的 http_status:404")
    for site, origin in routes().items():
        print(site, "→", origin)
    tid = str(uuid.UUID(input("正式 Tunnel UUID（取消請按 Ctrl+C） ").strip()))
    if not TOKEN.exists():
        install_token(getpass.getpass("正式 Tunnel token 或安裝指令（隱藏） "), tid)
    private(TOKEN)
    require(parse_token(TOKEN.read_text().strip()) == tid, "已有其他憑證，拒絕覆寫")
    approval = ROOT / "approved.json"
    if not approval.exists():
        with approval.open("x") as out:
            json.dump({"tunnel": tid, "routes": routes()}, out)
    tunnel_id()
    event("正式連接器設定已核對，尚未啟動")


def routes():
    return dict(zip(ORIGINS["public"], internal("public")))


def internal(mode):
    return tuple(f"http://{HOST}:{port}" for port in PORTS[mode])


def serve(name, mode):
    web, api = PORTS[mode]
    origin = ORIGINS[mode][0]
    env = BASE.copy()
    if name == "db":
        argv = db.postgres()
    elif name == "web":
        os.chdir(artifact(mode))
        env.update(
            web_env(mode),
            HOSTNAME=HOST,
            PORT=str(web),
            DATABASE_URL=db.url("web"),
            BETTER_AUTH_SECRET=db.keys()["auth"],
        )
        argv = [NODE, "server.js"]
    elif name == "api":
        env.update(
            AUTH_ISSUER=origin,
            AUTH_AUDIENCE="personai-api",
            CORS_ORIGINS=origin,
            AUTH_JWKS_URL=internal(mode)[0] + "/api/auth/jwks",
            DATABASE_URL=db.url("api"),
            WEBSOCKET_MAX_MESSAGE_BYTES="65536",
            WEBSOCKET_MAX_FRAMES_PER_SECOND="15",
        )
        argv = [
            venv(),
            "-IBm",
            "uvicorn",
            "--app-dir",
            API / "src",
            "personai_api.main:app",
            "--host",
            HOST,
            "--port",
            str(api),
            "--workers",
            "1",
            "--no-access-log",
            "--no-proxy-headers",
            "--ws-max-size",
            "65536",
            "--timeout-graceful-shutdown",
            "6",
        ]
    elif name == "tunnel" and mode == "public":
        tunnel_id()
        argv = [
            "/usr/bin/caffeinate",
            "-i",
            CF,
            "tunnel",
            "--no-autoupdate",
            "--metrics",
            f"{HOST}:{METRICS}",
            "--grace-period",
            "2s",
            "run",
            "--token-file",
            TOKEN,
        ]
    else:
        raise Problem("未知服務")
    os.execve(argv[0], argv, env)


def release(mode):
    digest = hashlib.sha256()
    for path in sorted((API / "src").rglob("*.py")):
        digest.update(str(path).encode() + sha(path).encode())
    launcher = hashlib.sha256()
    for name in ("main.py", "runtime.py", "database.py", "diagnostics.py", "jobs.py", "probe.py"):
        launcher.update(sha(HERE / name).encode())
    return {
        "launcher": launcher.hexdigest(),
        "mode": mode,
        "build": artifact(mode).name,
        "api": digest.hexdigest(),
        "dependencies": venv().parents[1].name,
    }


def probes(mode, external=False, verbose=False):
    web, api = ORIGINS[mode] if external else internal(mode)
    origin = ORIGINS[mode][0]
    checks = diagnostics.probe(web, api, browser_origin=origin)
    if external:
        checks.append(diagnostics.compare_jwks(internal(mode)[0], web))
    result = run(venv(), "-IB", HERE / "probe.py", api, origin, check=False, timeout=14)
    checks.append(("REST/JWT/WS", not result.returncode, "無效憑證應被拒絕，核對 JWT 與 WS 路由"))
    for name, ok, reason in checks:
        if verbose or not ok:
            print(name, "healthy" if ok else "failed " + reason)
    return all(ok for _, ok, _ in checks)


def ingress_ok(config):
    rules = config["config"]["ingress"]
    expected = [(url.split("//")[1], service) for url, service in routes().items()]
    return [(r.get("hostname", ""), r.get("service")) for r in rules] == expected + [
        ("", "http_status:404")
    ] and not any(r.get("path") for r in rules)


def sleep_assertion(pid):
    # caffeinate execs the utility in place and holds the assertion in a helper.
    output = run("/usr/bin/pmset", "-g", "assertions").stdout
    return bool(pid) and bool(
        re.search(
            rf"\(caffeinate\):[^\n]*PreventUserIdleSystemSleep[^\n]*\n"
            rf"\s*Details: caffeinate asserting on behalf of [^\n]*\(pid {pid}\)",
            output,
        )
    )


def verify_tunnel():
    tunnel_id()
    require(jobs.listener("tunnel", METRICS), "Tunnel 程序或監聽位址不符")
    require(sleep_assertion(jobs.job("tunnel")), "正式通道缺少防閒置睡眠宣告")
    try:
        _, data = diagnostics._request(f"http://{HOST}:{METRICS}/config", 3)
        valid = ingress_ok(json.loads(data))
    except (diagnostics._Issue, OSError, ValueError, TypeError, KeyError, AttributeError):
        valid = False
    require(valid, "無法確認正式通道兩條路由與 404，請核對 Cloudflare ingress")


def check_running(mode, verbose=False):
    require(db.verify()["ready"], "資料庫未完成初始化")
    db.check_schema()
    if verbose:
        print("PostgreSQL healthy / Better Auth 1.6.9 / Alembic 0004 / RLS")
        print("issuer / CORS", ORIGINS[mode][0], "audience personai-api")
        print("JWKS", internal(mode)[0] + "/api/auth/jwks")
    for name, port in zip(("web", "api"), PORTS[mode]):
        require(jobs.listener(name, port), f"{name} 未就緒或監聽位址錯誤")
    require(probes(mode, verbose=verbose), "內部路由檢查失敗，請執行 doctor")
    if mode == "public":
        verify_tunnel()
        if verbose:
            print("Named Tunnel / ingress / 404 / PreventUserIdleSystemSleep healthy")
        require(
            jobs.job("tunnel")
            and diagnostics.wait_http(f"http://{HOST}:{METRICS}/ready", 3)
            and probes(mode, external=True, verbose=verbose),
            "公開路由或 Tunnel 未通過驗證",
        )
    else:
        require(jobs.job("tunnel") is None, "本機模式仍有受管 Tunnel")


def stop_apps():
    for name in ("tunnel", "api", "web"):
        jobs.stop(name)


def launch(mode, restart=False):
    if mode == "local":
        jobs.stop("tunnel")
    else:
        tunnel_id()
        run(CF, "--version")
    db.check_sources()
    require("PostgreSQL) 17." in run(PG / "postgres", "--version").stdout, "請安裝 PostgreSQL 17")
    previous = read(STATE, {})
    target = release(mode)
    if (
        previous == target
        and not restart
        and all(jobs.job(name) for name in ("db", "web", "api"))
        and (mode == "local" or jobs.job("tunnel"))
    ):
        check_running(mode)
        require(cached(artifact(mode)), "快取不完整，請核對建置目錄")
        event(f"{mode} 已在執行，未重啟")
        return
    for name, port in zip(("web", "api"), PORTS[mode]):
        if not jobs.listener(name, port):
            jobs.free(port)
    if mode == "public" and not jobs.job("tunnel"):
        jobs.free(METRICS)
    prepare_api()
    prepare_web(mode)
    require(target == release(mode), "準備期間來源變動，請重試")
    stop_apps()
    save(STATE, {"mode": mode, "starting": True})
    try:
        db.ensure()
        jobs.start("web", mode)
        jobs.start("api", mode)
        web, api = internal(mode)
        require(
            diagnostics.wait_http(web + "/login", 22)
            and diagnostics.wait_http(api + "/server", 20),
            "Web 或 API 啟動逾時，請執行 doctor 並檢查 logs",
        )
        if mode == "public":
            for name, port in zip(("web", "api"), PORTS[mode]):
                require(jobs.listener(name, port), f"{name} 來源程序不符，拒絕公開")
            require(probes(mode), "服務檢查失敗，請檢查 logs")
            jobs.start("tunnel", mode)
            require(
                diagnostics.wait_http(f"http://{HOST}:{METRICS}/ready", 25),
                "Tunnel 未建立連線，請確認網路及 token",
            )
            verify_tunnel()
            require(
                diagnostics.wait_http(ORIGINS[mode][1] + "/server", 25),
                "正式 API 無回應，請檢查 DNS 與 Tunnel",
            )
        check_running(mode)
        save(STATE, target)
        event(f"{mode} healthy {ORIGINS[mode][0]}")
    except BaseException:
        stop_apps()
        raise


def offline_edge():
    # No authentication, redirects, shell proxy settings or response content.
    for site, path in zip(ORIGINS["public"], ("/login", "/server")):
        result = run(
            "/usr/bin/curl",
            "-q",
            "--noproxy",
            "*",
            "-s",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "--max-time",
            "4",
            site + path,
            check=False,
            timeout=6,
        )
        if result.returncode:
            print(site, "DNS/TLS unverified，離線可略過")
        elif result.stdout == "530":
            print(site, "DNS/TLS healthy，公開入口停止中 HTTP 530")
        else:
            print(site, "HTTP", result.stdout, "請檢查 DNS、快取或其他連接器")
            if result.stdout.startswith("2"):
                raise Problem("公開入口仍有回應，請檢查正式 Tunnel 的其他連接器")


def status(doctor=False):
    state = read(STATE, {})
    mode = state.get("mode", "local")
    jobs_now = {name: jobs.job(name) for name in ("db", "web", "api", "tunnel")}
    print(
        mode,
        " ".join(
            f"{name}={pid if pid else 'failed' if pid == 0 else 'stopped'}"
            for name, pid in jobs_now.items()
        ),
    )
    if doctor:
        for project in (WEB, API):
            rev = run("git", "rev-parse", "--short", "HEAD", cwd=project).stdout.strip()
            changed = run("git", "status", "--porcelain", cwd=project).stdout
            print(project.name, rev, "有工作樹變動" if changed else "乾淨")
        for name, args in (
            ("node", [NODE, "-v"]),
            ("Bun", [BUN, "-v"]),
            ("PostgreSQL", [PG / "postgres", "-V"]),
            ("cloudflared", [CF, "-v"]),
            ("Docker (選用)", ["docker", "info"]),
            ("Compose (選用)", ["docker", "compose", "version"]),
        ):
            try:
                ok = not run(*args, timeout=4, check=False).returncode
            except Problem:
                ok = False
            print(name, "healthy" if ok else "unverified / unavailable")
        for key in PORTS:
            print(
                key, "build", "healthy" if cached(artifact(key)) else "unverified，請執行 prepare"
            )
        print("Python", "ready" if venv().exists() else "請執行 prepare")
        conflicts = []
        for port in (*PORTS["local"], *PORTS["public"], db.PORT, METRICS):
            if port == METRICS and jobs_now["tunnel"]:
                continue
            if port in PORTS[mode] and jobs_now[("web", "api")[PORTS[mode].index(port)]]:
                continue
            if port == db.PORT and jobs_now["db"]:
                continue
            try:
                jobs.free(port)
            except Problem as exc:
                conflicts.append(port)
                print("failed", exc)
        if mode != "public" or not jobs_now["tunnel"]:
            print("Cloudflare WSS unverified，未啟用正式連線")
            offline_edge()
            try:
                tunnel_id()
                print("正式 Tunnel 憑證與路由設定相符")
            except Problem as exc:
                print(exc)
        last = read(FAILURE)
        if last:
            print("上次失敗", last["time"], last["message"])
        db.check_sources()
        if conflicts:
            return 2
    if all(pid is None for pid in jobs_now.values()):
        print("stopped")
        return 3
    try:
        check_running(mode, doctor)
        require(cached(artifact(mode)), "快取不完整，請核對建置目錄")
        require(release(mode) == state, "程式版本變動，請 restart")
    except Problem as exc:
        print("degraded" if any(jobs_now.values()) else "failed", exc)
        return 2 if any(jobs_now.values()) else 1
    print("healthy", ORIGINS[mode][0])
    return 0


def main():
    parser = argparse.ArgumentParser(prog="./personai")
    parser.add_argument(
        "action",
        choices=[
            "local",
            "public",
            "restart",
            "stop",
            "status",
            "doctor",
            "logs",
            "backup",
            "prepare",
            "setup",
        ],
    )
    action = parser.parse_args().action
    with (ROOT / "control.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("另一個操作進行中，請稍後重試")
            return 4
        start = time.monotonic()
        if action in ("doctor", "status"):
            return status(action == "doctor")
        if action == "logs":
            path = ROOT / "events.log"
            if path.exists():
                private(path)
                print("\n".join(path.read_text().splitlines()[-50:]))
            for name in ("db", "web", "api", "tunnel"):
                if jobs.job(name, details=True) is None:
                    print(name, "stopped")
            return 0
        if action == "setup":
            setup()
        elif action == "stop":
            stop_apps()
            jobs.stop("db")
            save(STATE, {"mode": read(STATE, {}).get("mode", "local"), "stopped": True})
        elif action == "backup":
            db.backup()
        elif action == "prepare":
            db.check_sources()
            prepare_api()
            for mode in PORTS:
                prepare_web(mode)
        else:
            mode = action
            if action == "restart":
                current = read(STATE, {})
                require(
                    "build" in current and any(jobs.job(n) is not None for n in ("web", "api")),
                    "沒有執行中的模式，請明確指定 local 或 public",
                )
                mode = current["mode"]
                if mode == "public":
                    require(jobs.job("tunnel"), "通道已停用，請明確指定 local 或 public")
            try:
                launch(mode, action == "restart")
            except BaseException:
                if mode == "public":
                    jobs.stop("tunnel")
                raise
        event(f"{action} 完成 {time.monotonic() - start:.2f}s")
        return 0


if __name__ == "__main__":
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(ROOT)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    try:
        if len(sys.argv) == 4 and sys.argv[1] == "_serve":
            require(os.getppid() == 1, "僅允許 launchd 執行受管服務")
            serve(*sys.argv[2:])
        sys.exit(main())
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - sanitize the CLI boundary
        reason = (
            str(exc)
            if isinstance(exc, Problem)
            else f"{type(exc).__name__}，請檢查相依套件、權限與 doctor"
        )
        event("failed " + reason)
        save(FAILURE, {"time": time.strftime("%F %T"), "message": reason})
        sys.exit(1)
