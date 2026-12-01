#!/usr/bin/env python3
"""One-command launcher for GarageBol (also supports `streamlit run run_garagebol.py`).

    python run_garagebol.py

1. checks that .env exists and MONGODB_URI is a valid MongoDB connection string
2. pings MongoDB and seeds the reference data (idempotent)
3. starts FastAPI (http://127.0.0.1:8000) and waits for /health
4. starts Streamlit (http://localhost:8501) and opens your browser
5. Ctrl+C stops both cleanly
"""
from __future__ import annotations

import os
import runpy
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

API_HOST, API_PORT, UI_PORT = "127.0.0.1", 8000, 8501
_EMBEDDED_LOCK = threading.Lock()


def fail(message: str) -> "None":
    print(f"\n❌ {message}\n")
    sys.exit(1)


def port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((API_HOST, port)) == 0


def _ensure_embedded_api() -> None:
    """When launched via `streamlit run run_garagebol.py` (e.g. Streamlit Cloud),
    start FastAPI once in a background daemon thread before running frontend/app.py."""
    with _EMBEDDED_LOCK:
        if port_busy(API_PORT):
            return
        os.environ.setdefault("API_INTERNAL_URL", f"http://{API_HOST}:{API_PORT}")

        def _serve() -> None:
            import asyncio
            import uvicorn

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            cfg = uvicorn.Config(
                "backend.main:app",
                host=API_HOST,
                port=API_PORT,
                log_level="warning",
                loop="asyncio",
            )
            server = uvicorn.Server(cfg)
            loop.run_until_complete(server.serve())

        threading.Thread(target=_serve, daemon=True, name="garagebol-api").start()
        health_url = f"http://{API_HOST}:{API_PORT}/health"
        deadline = time.time() + 8
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                pass
            time.sleep(0.2)


def stop(proc: subprocess.Popen | None, name: str) -> None:
    if proc and proc.poll() is None:
        print(f"Stopping {name} ...")
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> None:
    print("=" * 60 + "\n 🏍️  GarageBol launcher\n" + "=" * 60)

    # 1. .env ---------------------------------------------------------------
    env_file = ROOT / ".env"
    if not env_file.exists():
        example = ROOT / ".env.example"
        if example.exists():
            shutil.copy(example, env_file)
        fail("No .env file found. I created one from .env.example.\n"
             "   Open .env, paste your MongoDB Atlas connection string into MONGODB_URI, save, and run again.\n"
             "   (See README.md > 'MongoDB Atlas cloud setup'.)")

    from backend import config

    ok, message = config.validate_atlas_uri()
    if not ok:
        fail(f"MONGODB_URI problem: {message}")
    print("✔ .env found, MONGODB_URI is valid")

    # 2. Atlas ping + seed ----------------------------------------------------
    from backend.database import AtlasConnectionError, ensure_indexes, get_db, ping
    from backend.seed_db import seed

    print("… contacting MongoDB (can take a few seconds)")
    try:
        latency = ping()
        db = get_db()
        ensure_indexes(db)
        result = seed(db)
    except AtlasConnectionError as exc:
        fail(f"Cannot use MongoDB:\n   {exc}")
    print(f"✔ MongoDB ping OK ({latency} ms) · database '{config.DB_NAME}' · "
          f"{result['spare_parts_total']} spare parts, {result['mechanics_total']} mechanics")

    # 3. FastAPI --------------------------------------------------------------
    for port, name in ((API_PORT, "API"), (UI_PORT, "UI")):
        if port_busy(port):
            fail(f"Port {port} is already in use (needed for the {name}). Close the other program and retry.")

    api = ui = None
    try:
        api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", API_HOST, "--port", str(API_PORT)],
            cwd=ROOT,
        )
        health_url = f"http://{API_HOST}:{API_PORT}/health"
        deadline = time.time() + 45
        while True:
            if api.poll() is not None:
                fail("FastAPI exited unexpectedly - see the error above.")
            try:
                with urllib.request.urlopen(health_url, timeout=3) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                pass
            if time.time() > deadline:
                fail("FastAPI did not become healthy within 45 seconds.")
            time.sleep(0.5)
        print(f"✔ FastAPI is up: {health_url}   (interactive docs: http://{API_HOST}:{API_PORT}/docs)")

        # 4. Streamlit ----------------------------------------------------------
        ui = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "frontend/app.py",
             "--server.port", str(UI_PORT), "--server.headless", "true",
             "--browser.gatherUsageStats", "false"],
            cwd=ROOT,
        )
        url = f"http://localhost:{UI_PORT}"
        time.sleep(3)
        print(f"\n🚀 GarageBol is running →  {url}\n   Press Ctrl+C to stop everything.\n")
        try:
            webbrowser.open(url)
        except Exception:
            pass

        while True:
            if api.poll() is not None:
                print("FastAPI stopped.")
                break
            if ui.poll() is not None:
                print("Streamlit stopped.")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down ...")
    finally:
        stop(ui, "Streamlit")
        stop(api, "FastAPI")
        print("Bye 👋")


def _running_inside_streamlit() -> bool:
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        return get_script_run_ctx() is not None
    except Exception:
        return False


if _running_inside_streamlit():
    # Executed by `streamlit run run_garagebol.py` (e.g., Streamlit Community Cloud)
    _ensure_embedded_api()
    runpy.run_path(str(ROOT / "frontend" / "app.py"), run_name="__main__")
elif __name__ == "__main__":
    main()
