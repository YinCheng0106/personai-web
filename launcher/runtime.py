"""Private runtime, deterministic build inputs and fixed origins."""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE.parent
API = WEB.parent / "personai-api"
ROOT = Path.home() / ".local/share/personai-runtime/production"
PG = Path("/opt/homebrew/opt/postgresql@17/bin")
PYTHON = "/opt/homebrew/bin/python3.12"
NODE = "/opt/homebrew/bin/node"
BUN = Path.home() / ".bun/bin/bun"
CF = "/opt/homebrew/bin/cloudflared"
HOST = "127.0.0.1"
PORTS = {"local": (3410, 8410), "public": (3310, 8310)}
ORIGINS = {
    "local": ("http://localhost:3410", "http://localhost:8410"),
    "public": ("https://personai.yincheng.app", "https://personai-api.yincheng.app"),
}
BASE = {
    "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
    "HOME": str(Path.home()),
    "LC_ALL": "C",
    "NEXT_TELEMETRY_DISABLED": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHON_DOTENV_DISABLED": "1",
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
}
MODEL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
MODEL_SHA = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"
LOCK = HERE / "requirements.lock"
WHEELS = ROOT.parent / "demo-local/api/phase2c2-20261105-b/wheelhouse"


class Problem(Exception):
    """Only static messages or validated identifiers. Never include child output."""


def require(ok, message):
    if not ok:
        raise Problem(message)


def private(path):
    info = path.lstat()
    require(
        path.resolve() == path
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077
        and (path.is_dir() or (path.is_file() and info.st_nlink == 1)),
        f"拒絕不安全路徑，檢查擁有者和權限 {path.name}",
    )


def save(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(json.dumps(value).encode())
    os.replace(f.name, path)


def read(path, default=None):
    if not path.exists():
        return default
    private(path)
    return json.loads(path.read_bytes())


def event(message):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + message
    print(line, flush=True)
    with (ROOT / "events.log").open("a") as out:
        print(line, file=out)


def run(*args, env=None, cwd=ROOT, timeout=15, data=None, error=None, check=True):
    name = Path(args[0]).name
    try:
        result = subprocess.run(
            args,
            input=data or "",
            text=True,
            errors="replace",
            check=False,
            capture_output=True,
            cwd=cwd,
            env=BASE | (env or {}),
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise Problem(f"{name} 無法執行或逾時，請檢查安裝與 ./personai doctor") from None
    if check and result.returncode:
        raise Problem(error or f"{name} 失敗，請檢查安裝與 ./personai doctor")
    return result


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def venv():
    return ROOT / ("python-" + sha(LOCK)[:16]) / "bin/python"


def prepare_api():
    directory = venv().parents[1]
    marker = directory / "ready"
    if not marker.exists():
        event("準備 Python 3.12 相依套件")
        run(PYTHON, "-m", "venv", directory, timeout=90)
        source = ["--no-index", "--find-links", WHEELS] if WHEELS.is_dir() else []
        run(
            venv(),
            "-Im",
            "pip",
            "install",
            "--require-hashes",
            "--only-binary=:all:",
            *source,
            "-r",
            LOCK,
            timeout=300,
            error="pip 安裝失敗，請核對 wheel 快取、Python 版本及網路",
        )
        run(venv(), "-Im", "pip", "check")
        marker.touch()
    run(
        venv(),
        "-Ic",
        "import uvicorn,fastapi,psycopg,alembic,jwt,websockets",
        error="Python 快取不完整，請檢查專用 venv",
    )


def web_env(mode):
    web, api = ORIGINS[mode]
    return {
        "NODE_ENV": "production",
        "PERSONAI_PUBLIC_TUNNEL": "1" if mode == "public" else "0",
        "AUTH_ISSUER": web,
        "AUTH_AUDIENCE": "personai-api",
        "BETTER_AUTH_URL": web,
        "BETTER_AUTH_TRUSTED_ORIGINS": web,
        "NEXT_PUBLIC_BETTER_AUTH_URL": web,
        "NEXT_PUBLIC_API_BASE": api,
        "NEXT_PUBLIC_WS_BASE": api.replace("http", "ws", 1),
        "NEXT_PUBLIC_MEDIAPIPE_WASM_BASE": "/vision/wasm",
        "NEXT_PUBLIC_POSE_MODEL_PATH": "/vision/pose.task",
    }


def inputs():
    for name in (
        "package.json",
        "bun.lock",
        "tsconfig.json",
        "postcss.config.mjs",
        "next.config.mjs",
        "scripts/verify_local_fonts.mjs",
    ):
        yield WEB / name
    for root in ("src", "public"):
        for path in sorted((WEB / root).rglob("*")):
            require(not path.is_symlink(), "建置輸入不可包含符號連結")
            if path.is_file() and path.name != ".DS_Store":
                require(not path.name.startswith(".env"), "請移出 src/public 中的環境檔")
                yield path


def artifact(mode):
    digest = hashlib.sha256(json.dumps(web_env(mode), sort_keys=True).encode())
    digest.update(run(NODE, "-v").stdout.encode())
    digest.update(("standalone-v1" + MODEL_SHA).encode())
    for path in inputs():
        require(path.resolve() == path, "請檢查建置輸入路徑")
        digest.update(str(path.relative_to(WEB)).encode() + sha(path).encode())
    return ROOT / (mode + "-" + digest.hexdigest()[:24])


def cached(dest):
    files = (
        "server.js",
        ".next/BUILD_ID",
        "public/vision/pose.task",
        "public/vision/wasm/vision_wasm_internal.wasm",
    )
    return (
        dest.is_dir()
        and all((dest / f).is_file() for f in files)
        and sha(dest / files[2]) == MODEL_SHA
    )


def prepare_web(mode):
    dest = artifact(mode)
    if cached(dest):
        event(f"{mode} Next.js 快取命中")
        return dest
    require(not dest.exists(), "建置快取不完整，請先檢查快取目錄")
    model = ROOT / "pose.task"
    if not model.exists():
        with urllib.request.urlopen(MODEL, timeout=25) as response:
            data = response.read(6_000_000)
        require(hashlib.sha256(data).hexdigest() == MODEL_SHA, "MediaPipe 模型雜湊不符")
        with model.open("xb") as out:
            out.write(data)
    require(sha(model) == MODEL_SHA, "本機 MediaPipe 模型損壞")
    event(f"{mode} Next.js production build")
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        work = Path(tmp)
        for path in inputs():
            target = work / path.relative_to(WEB)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        with (work / "next.config.mjs").open("a") as config:
            config.write('\nnextConfig.output = "standalone"\n')
        run(
            BUN,
            "install",
            "--frozen-lockfile",
            "--ignore-scripts",
            cwd=work,
            timeout=240,
            error="Bun 安裝失敗，請核對 bun.lock、快取與網路",
        )
        vision = work / "public/vision"
        shutil.copytree(work / "node_modules/@mediapipe/tasks-vision/wasm", vision / "wasm")
        shutil.copyfile(model, vision / "pose.task")
        env = web_env(mode) | {
            "BETTER_AUTH_SECRET": secrets.token_hex(32),
            "DATABASE_URL": "postgresql://127.0.0.1:1/build_disabled",
        }
        run(
            NODE,
            "node_modules/next/dist/bin/next",
            "build",
            cwd=work,
            env=env,
            timeout=360,
            error="Next.js 建置失敗，請檢查 typecheck、字型與磁碟空間",
        )
        output = work / ".next/standalone"
        shutil.move(work / ".next/static", output / ".next/static")
        shutil.move(work / "public", output / "public")
        require(artifact(mode) == dest and cached(output), "建置期間來源變動或輸出不完整")
        output.rename(dest)
    return dest
