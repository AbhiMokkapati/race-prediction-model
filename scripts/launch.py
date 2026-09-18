"""
Single-command local dev launcher: starts the FastAPI backend, waits for it
to report healthy, then starts the Vite frontend dev server, and tears both
down cleanly on Ctrl+C. Mirrors the orchestration pattern in the sibling
Political-Bias-Analyzer project's scripts/launch.js (spawn -> wait-on-health
-> spawn next -> clean teardown), adapted for this project's stack
(uvicorn + vite instead of mongo + express + vite).

Usage:
    python scripts/launch.py
"""
import subprocess
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_HEALTH_URL = "http://127.0.0.1:8000/api/health"
HEALTH_TIMEOUT_S = 30
IS_WINDOWS = sys.platform.startswith("win")


def wait_for_http(url, timeout_s):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(0.5)
    return False


def kill_tree(proc):
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                        capture_output=True)
    else:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    print("Starting backend (uvicorn)...")
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--port", "8000", "--reload"],
        cwd=ROOT,
    )

    print(f"Waiting for backend health check at {BACKEND_HEALTH_URL} ...")
    if not wait_for_http(BACKEND_HEALTH_URL, HEALTH_TIMEOUT_S):
        print("Backend did not become healthy in time - stopping.")
        kill_tree(backend)
        sys.exit(1)
    print("Backend is healthy.")

    print("Starting frontend (vite dev)...")
    npm_cmd = "npm.cmd" if IS_WINDOWS else "npm"
    frontend = subprocess.Popen([npm_cmd, "run", "dev"], cwd=ROOT / "frontend")

    print("\nBoth servers are running:")
    print("  Backend:  http://localhost:8000")
    print("  Frontend: http://localhost:5173")
    print("\nPress Ctrl+C to stop both.\n")

    try:
        while True:
            if backend.poll() is not None:
                print("Backend exited unexpectedly.")
                break
            if frontend.poll() is not None:
                print("Frontend exited unexpectedly.")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        kill_tree(frontend)
        kill_tree(backend)
        print("Stopped.")


if __name__ == "__main__":
    main()
