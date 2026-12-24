"""Run or test PlexScope locally: python local_app.py [--test]."""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Event, Thread
import webbrowser

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"


def port_number(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("Port must be between 1 and 65535")
    return port


def ensure_runtime() -> None:
    """Use a prepared project environment when launched with the system Python."""
    supported = (3, 11) <= sys.version_info[:2] < (3, 15)
    installed = all(importlib.util.find_spec(name) is not None for name in (
        "uvicorn", "fastapi", "pydantic_settings", "plexapi", "psutil",
    ))
    if supported and installed:
        return
    environment = ROOT / ".venv-dev"
    executable = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if executable.is_file() and Path(sys.prefix).resolve() != environment.resolve():
        os.execv(str(executable), [str(executable), str(ROOT / "local_app.py"), *sys.argv[1:]])
    raise RuntimeError(
        "PlexScope needs Python 3.11–3.14 and its dependencies. "
        "Create .venv-dev with a supported Python and install with "
        'python -m pip install -e ".[dev]" inside that environment. See README.md.'
    )


def run_command(command: list[str], cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def npm_executable() -> str:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if npm is None:
        raise RuntimeError("npm was not found. Install a supported Node.js release; see README.md.")
    if not (FRONTEND / "node_modules").is_dir():
        raise RuntimeError("Frontend dependencies are missing. Run npm ci in the frontend directory first.")
    return npm


def configured_port() -> int:
    sys.path.insert(0, str(ROOT / "backend"))
    from pydantic import ValidationError
    from plexscope.config import Settings

    try:
        return Settings().port
    except ValidationError as exc:
        fields = sorted({str(error["loc"][0]) for error in exc.errors() if error["loc"]})
        raise RuntimeError("Invalid .env configuration. Check these settings: " + ", ".join(fields)) from None


def serve(port: int, open_browser: bool) -> int:
    import uvicorn

    url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(uvicorn.Config("plexscope.main:app", host="127.0.0.1", port=port))
    stopped = Event()

    def open_when_ready() -> None:
        while not stopped.wait(0.1):
            if server.started:
                try:
                    if not webbrowser.open(url):
                        print(f"Open {url} in your browser.", flush=True)
                except Exception:
                    print(f"Open {url} in your browser.", flush=True)
                return

    watcher = Thread(target=open_when_ready, daemon=True) if open_browser else None
    if watcher:
        watcher.start()
    print(f"Starting PlexScope at {url} · Stop with Ctrl+C", flush=True)
    try:
        server.run()
    finally:
        stopped.set()
        if watcher:
            watcher.join(timeout=1)
    return 0 if server.started else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run or test PlexScope on this computer.")
    parser.add_argument("--port", type=port_number, default=None, help="Override PLEXSCOPE_PORT from .env (default: 8000)")
    parser.add_argument("--skip-build", action="store_true", help="Serve the existing frontend build")
    parser.add_argument("--test", action="store_true", help="Run pytest, Vitest and the frontend build, then exit")
    parser.add_argument("--no-browser", action="store_true", help="Start without opening a browser")
    args = parser.parse_args(argv)
    try:
        ensure_runtime()
        if args.test:
            npm = npm_executable()
            run_command([sys.executable, "-m", "pytest"], ROOT)
            run_command([npm, "test"], FRONTEND)
            run_command([npm, "run", "build"], FRONTEND)
            print("PlexScope tests and frontend build passed.", flush=True)
            return 0
        port = configured_port()
        if args.port is not None:
            port = args.port
        if not args.skip_build:
            print("Building dashboard…", flush=True)
            run_command([npm_executable(), "run", "build"], FRONTEND)
        if not (FRONTEND / "dist" / "index.html").is_file():
            raise RuntimeError("Frontend build is missing. Run local_app.py without --skip-build.")
        # Import only after building: the app mounts dist when it is created.
        sys.path.insert(0, str(ROOT / "backend"))
        os.chdir(ROOT)
        return serve(port, open_browser=not args.no_browser)
    except (RuntimeError, OSError) as exc:
        print(f"PlexScope: {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print("PlexScope: a build or test command failed; see its output above.", file=sys.stderr)
        return exc.returncode if exc.returncode > 0 else 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
