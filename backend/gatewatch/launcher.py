import argparse
import hashlib
import os
import platform
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
NEXT = FRONTEND / "node_modules" / "next" / "dist" / "bin" / "next"
HOST = "127.0.0.1"
WEB_PORT = 3000
API_PORT = 8000


def executable(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(f"Install {name} and make it available on PATH.")
    return path


def prepare_frontend(node: str, npm: str) -> None:
    lockfile = (FRONTEND / "package-lock.json").read_bytes()
    manifest = (FRONTEND / "package.json").read_bytes()
    node_version = subprocess.check_output([node, "--version"])
    platform_id = f"{sys.platform}:{platform.machine()}".encode()
    signature = hashlib.sha256(b"\0".join((lockfile, manifest, node_version, platform_id))).hexdigest()
    stamp = FRONTEND / "node_modules" / ".gatewatch-install"
    if not (NEXT.is_file() and stamp.is_file() and stamp.read_text(encoding="ascii") == signature):
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], check=True, cwd=FRONTEND)
        stamp.write_text(signature, encoding="ascii")
    subprocess.run([npm, "run", "build"], check=True, cwd=FRONTEND)


def check_ports() -> None:
    occupied = []
    for port in (WEB_PORT, API_PORT):
        with socket.socket() as connection:
            connection.settimeout(0.5)
            if connection.connect_ex((HOST, port)) == 0:
                occupied.append(str(port))
    if occupied:
        ports = ", ".join(occupied)
        raise RuntimeError(f"Local port(s) {ports} are already in use. Check whether Gatewatch is running.")


@contextmanager
def starter_lock():
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    with (cache / "starter.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("Another Gatewatch starter is active in this checkout.") from error
        yield


def serve(node: str) -> None:
    from uvicorn import Config, Server

    server = Server(Config(
        "gatewatch.api:app", host=HOST, port=API_PORT, access_log=False, timeout_graceful_shutdown=5,
    ))
    dashboard = subprocess.Popen(
        [node, str(NEXT), "start", "--hostname", HOST, "--port", str(WEB_PORT)], cwd=FRONTEND,
    )

    def stop_api_when_dashboard_exits() -> None:
        dashboard.wait()
        server.should_exit = True

    Thread(target=stop_api_when_dashboard_exits, daemon=True).start()
    try:
        print(f"Open http://{HOST}:{WEB_PORT} in your browser. Press Ctrl+C to stop Gatewatch.", flush=True)
        server.run()
        if dashboard.poll() is not None:
            raise RuntimeError(f"The dashboard exited with code {dashboard.returncode}.")
        if not server.started:
            raise RuntimeError("The Gatewatch API did not start.")
    finally:
        if dashboard.poll() is None:
            dashboard.terminate()
            try:
                dashboard.wait(timeout=5)
            except subprocess.TimeoutExpired:
                dashboard.kill()
                dashboard.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description="Install and run Gatewatch.")
    parser.add_argument("--setup-only", action="store_true", help="Download dependencies and models, then build.")
    options = parser.parse_args()

    try:
        if not options.setup_only:
            check_ports()
        with starter_lock():
            node = executable("node")
            npm = executable("npm.cmd" if os.name == "nt" else "npm")
            os.environ.setdefault("npm_config_cache", str(ROOT / ".cache" / "npm"))
            os.environ["NEXT_TELEMETRY_DISABLED"] = "1"

            from .install_models import main as install_models

            install_models()
            prepare_frontend(node, npm)
            if options.setup_only:
                print("Gatewatch setup complete.")
            else:
                check_ports()
                serve(node)
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Gatewatch: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
