#!/usr/bin/env python3
"""
test_telemetry_dashboard.py
============================
Live automated client test for telemetry_dashboard.py.

It launches the dashboard server as a background process, then performs real
HTTP requests against:

  GET /dashboard         -> expect HTTP 200, Content-Type text/html
  GET /metrics/latest   -> expect HTTP 200, Content-Type application/json
  GET /metrics/history  -> expect HTTP 200, Content-Type application/json

Asserts every request returns HTTP 200 OK with a valid content type, prints
the captured responses, then terminates the server cleanly and reports the
overall result (PASS / FAIL).

Only the Python Standard Library is used.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVICE_PATH = os.path.join(BASE_DIR, "telemetry_dashboard.py")

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8899
DASHBOARD_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/dashboard"
LATEST_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/metrics/latest"
HISTORY_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/metrics/history"

REQUIRED_JSON_KEYS = {
    "timestamp_utc",
    "cpu_load_or_disk_free_gb",
    "gpu_temp_c",
    "gpu_vram_free_gb",
}


def http_get(url):
    """Perform a GET request and return (status, raw_text, content_type)."""
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, None, exc.headers.get("Content-Type", "")
    except Exception as exc:  # network-level failure
        return -1, None, ""
    return status, raw, ctype


def wait_for_dashboard(timeout=20.0):
    """Poll /dashboard until it responds 200, or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        status, raw, _ = http_get(DASHBOARD_URL)
        if status == 200:
            return True
        time.sleep(0.3)
    return False


def wait_for_latest(timeout=15.0):
    """Poll /metrics/latest until it returns a non-empty 200 JSON object.

    The daemon inserts its first sample after 2s, so wait briefly for that.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        status, raw, _ = http_get(LATEST_URL)
        if status == 200:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and parsed:
                    return True
            except json.JSONDecodeError:
                pass
        time.sleep(0.3)
    return False


def terminate_server(proc):
    """Terminate the server process and wait for it to exit cleanly."""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
    else:
        proc.wait(timeout=10)
    # Give the OS a moment to release sockets before exit.
    time.sleep(0.5)


def main():
    print("=" * 72)
    print("Live client test: telemetry_dashboard.py")
    print("=" * 72)

    if not os.path.exists(SERVICE_PATH):
        print(f"FAIL: service file not found: {SERVICE_PATH}")
        return 1

    print(f"[test] launching dashboard server process: {SERVICE_PATH}")
    proc = subprocess.Popen(
        [sys.executable, SERVICE_PATH],
        cwd=BASE_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,  # isolate the server so it can be terminated
    )

    try:
        # ---- wait for the server to come up ----
        ready = wait_for_dashboard()
        print(f"[test] /dashboard reachable after {time.time()}s -> {'OK' if ready else 'TIMEOUT'}")
        if not ready:
            print("FAIL: dashboard server did not become ready")
            return 1

        # The daemon inserts its first sample ~2s after start; wait for it.
        latest_ok = wait_for_latest()
        print(f"[test] /metrics/latest populated after {time.time()}s -> {'OK' if latest_ok else 'TIMEOUT'}")
        if not latest_ok:
            print("FAIL: /metrics/latest did not return a populated record")
            return 1

        # ---- GET /dashboard ----
        print("\n[test] GET /dashboard")
        status_d, raw_d, ctype_d = http_get(DASHBOARD_URL)
        print(f"[test] HTTP status: {status_d}")
        print(f"[test] Content-Type: {ctype_d}")
        print(f"[test] body length: {len(raw_d) if raw_d else 0} chars")
        assert status_d == 200, f"expected 200 for /dashboard, got {status_d}"
        assert "text/html" in ctype_d, f"expected text/html content type, got {ctype_d}"
        assert "<html" in raw_d.lower(), "/dashboard must serve an HTML document"
        assert "Telemetry Dashboard" in raw_d, "/dashboard HTML missing dashboard title"

        # ---- GET /metrics/latest ----
        print("\n[test] GET /metrics/latest")
        status_m, raw_m, ctype_m = http_get(LATEST_URL)
        print(f"[test] HTTP status: {status_m}")
        print(f"[test] Content-Type: {ctype_m}")
        try:
            latest = json.loads(raw_m)
        except json.JSONDecodeError:
            latest = None
        print(f"[test] parsed keys: {sorted(latest.keys()) if isinstance(latest, dict) else None}")
        assert status_m == 200, f"expected 200 for /metrics/latest, got {status_m}"
        assert "application/json" in ctype_m, f"expected application/json content type, got {ctype_m}"
        assert isinstance(latest, dict), "/metrics/latest must return a JSON object"
        assert REQUIRED_JSON_KEYS.issubset(latest.keys()), (
            "/metrics/latest missing required keys; got "
            f"{sorted(latest.keys()) if isinstance(latest, dict) else None}"
        )
        assert latest.get("timestamp_utc"), "/metrics/latest timestamp_utc must be non-null"

        # ---- GET /metrics/history ----
        print("\n[test] GET /metrics/history")
        status_h, raw_h, ctype_h = http_get(HISTORY_URL)
        print(f"[test] HTTP status: {status_h}")
        print(f"[test] Content-Type: {ctype_h}")
        try:
            history = json.loads(raw_h)
        except json.JSONDecodeError:
            history = None
        print(f"[test] parsed type: {type(history).__name__}, length: "
              f"{len(history) if isinstance(history, list) else 'n/a'}")
        assert status_h == 200, f"expected 200 for /metrics/history, got {status_h}"
        assert "application/json" in ctype_h, f"expected application/json content type, got {ctype_h}"
        assert isinstance(history, list), "/metrics/history must return a JSON array"
        assert len(history) <= 10, "/metrics/history must contain at most 10 records"

        print("\n[test] ALL ASSERTIONS PASSED")
        print("[test] Live client test: PASS")
        return 0

    finally:
        # ---- clean shutdown: terminate server, no hung sockets/orphan processes ----
        print("\n[test] terminating dashboard server process ...")
        terminate_server(proc)
        print("[test] server terminated cleanly")


if __name__ == "__main__":
    sys.exit(main())
