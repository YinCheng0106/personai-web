"""One-shot launchd jobs. Never signal a PID or adopt a job by name alone."""

import os
import plistlib
import re
import socket
import time

from runtime import HERE, HOST, PYTHON, ROOT, Problem, event, private, require, run

DOMAIN = f"gui/{os.getuid()}"
PREFIX = "app.yincheng.personai.production."


def free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port))
        except OSError:
            raise Problem(f"連接埠 {port} 被占用，請用 lsof -nP -iTCP:{port} 查明來源") from None


def job(name, details=False):
    label = PREFIX + name
    path = ROOT / (name + ".plist")
    result = run("launchctl", "print", DOMAIN + "/" + label, check=False)
    if result.returncode:
        require("Could not find service" in result.stderr, "無法確認 launchd 使用者工作階段")
        return None
    private(path)
    args = plistlib.loads(path.read_bytes())["ProgramArguments"]
    expected = [PYTHON, "-IB", str(HERE / "main.py"), "_serve", name]
    lines = [s.strip() for s in result.stdout.splitlines()]
    require(
        f"path = {path}" in lines and args[:5] == expected and all(a in lines for a in args),
        f"{name} launchd 身分不符，拒絕接管",
    )
    pid = re.search(r"^\s*pid = (\d+)$", result.stdout, re.MULTILINE)
    if details:
        code = re.search(r"last exit code = (-?\d+)", result.stdout)
        print(name, "running" if pid else "exited", "last exit", code[1] if code else "—")
    return int(pid[1]) if pid else 0


def start(name, mode="local"):
    require(job(name) is None, f"{name} 已註冊，請先檢查 status")
    path = ROOT / (name + ".plist")
    config = {
        "Label": PREFIX + name,
        "RunAtLoad": True,
        "KeepAlive": False,
        "WorkingDirectory": str(ROOT),
        "Umask": 0o077,
        "ExitTimeOut": 15,
        "ProgramArguments": [PYTHON, "-IB", str(HERE / "main.py"), "_serve", name, mode],
    }
    if path.exists() or path.is_symlink():
        private(path)
    path.write_bytes(plistlib.dumps(config))
    run(
        "launchctl",
        "bootstrap",
        DOMAIN,
        path,
        error=f"{name} launchd 載入失敗，請確認已登入 Mac 圖形工作階段",
    )
    event(f"{name} launchd 已載入")


def listener(name, port):
    pid = job(name)
    if not pid:
        return False
    result = run("lsof", "-nP", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN", "-Fn", check=False)
    return [line for line in result.stdout.splitlines() if line.startswith("n")] == [
        f"n{HOST}:{port}"
    ]


def stop(name):
    if job(name) is None:
        return
    run(
        "launchctl",
        "bootout",
        DOMAIN + "/" + PREFIX + name,
        timeout=30,
        error=f"{name} 停止失敗，請核對 launchctl print",
    )
    deadline = time.monotonic() + 25
    while job(name) is not None:
        require(time.monotonic() < deadline, f"{name} 停止逾時")
        time.sleep(0.2)
    event(f"{name} 已停止")
