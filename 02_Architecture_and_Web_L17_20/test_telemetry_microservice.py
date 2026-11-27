#!/usr/bin/env python3
"""
test_telemetry_microservice.py
=============================
Live integration test for telemetry_microservice.py.

It launches the microservice as a background process, sends real HTTP
requests (via urllib.request) to /health and /metrics/latest, asserts the
HTTP status is 200 OK and that the JSON payload contains non-null telemetry,
prints the captured JSON responses, then terminates the server cleanly.

Only the Python Standard Library is used.
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

SERVICE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "telemetry_microservice.py")
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8899
HEALTH_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/health"
METRICS_URL = f"http://{SERVER_HOST}:{SERVER_PORT}/metrics/latest"

REQUIRED_TELEMETRY_KEYS = {
    "timestamp_utc",
    "cpu_load_or_disk_free_gb",
    "gpu_temp_c",
    "gpu_vram_free_gb",
}


def http_get(url):
    """Perform a GET request and return (status, parsed_json_or_None)."""
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception as exc:  # network-level failure
        return -1, {"error": str(exc)}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return status, None
    return status, parsed


def wait_for_server(url, timeout=20.0):
    """Poll /health until it responds 200, or timeout."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        status, payload = http_get(url)
        last = (status, payload)
        if status == 200 and isinstance(payload, dict) and payload.get("status") == "UP":
            return True, last
        time.sleep(0.3)
    return False, last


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
    print("Live integration test: telemetry_microservice.py")
    print("=" * 72)

    if not os.path.exists(SERVICE_PATH):
        print(f"FAIL: service file not found: {SERVICE_PATH}")
        return 1

    print(f"[test] launching server process: {SERVICE_PATH}")
    server_proc = subprocess.Popen(
        [sys.executable, SERVICE_PATH],
        cwd=os.path.dirname(os.path.abspath(SERVICE_PATH)),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,  # isolate the server so it can be terminated
    )

    try:
        # ---- wait for the server to come up ----
        ok, health = wait_for_server(HEALTH_URL)
        print(f"[test] /health ready after {time.time()}s -> status={health[0] if health else None}")
        if not ok:
            out = (health[1] if health else {}).get("error", "unknown") if health else "timeout"
            print(f"FAIL: server did not become healthy: {out}")
            return 1

        # ---- GET /health ----
        print("\n[test] GET /health")
        status_h, health_json = http_get(HEALTH_URL)
        print(f"[test] HTTP status: {status_h}")
        print(f"[test] captured JSON: {json.dumps(health_json, ensure_ascii=False)}")
        assert status_h == 200, f"expected 200 for /health, got {status_h}"
        assert isinstance(health_json, dict), "/health must return a JSON object"
        assert health_json.get("status") == "UP", "/health status must be UP"
        assert health_json.get("service") == "TelemetryEngine", "/health service name mismatch"
        assert health_json.get("timestamp"), "/health timestamp must be non-null"

        # ---- GET /metrics/latest ----
        print("\n[test] GET /metrics/latest")
        status_m, metrics_json = http_get(METRICS_URL)
        print(f"[test] HTTP status: {status_m}")
        print(f"[test] captured JSON: {json.dumps(metrics_json, ensure_ascii=False)}")
        assert status_m == 200, f"expected 200 for /metrics/latest, got {status_m}"
        assert isinstance(metrics_json, dict), "/metrics/latest must return a JSON object"
        assert set(metrics_json.keys()) >= REQUIRED_TELEMETRY_KEYS, (
            "/metrics/latest must contain telemetry fields; got "
            f"{sorted(metrics_json.keys()) if metrics_json else None}"
        )
        assert metrics_json.get("timestamp_utc"), "/metrics/latest timestamp_utc must be non-null"
        assert metrics_json.get("cpu_load_or_disk_free_gb") is not None, (
            "/metrics/latest cpu_load_or_disk_free_gb must be non-null"
        )
        # Non-null telemetry: at least the timestamp + cpu field must be present.
        assert metrics_json.get("timestamp_utc") and metrics_json.get("cpu_load_or_disk_free_gb") is not None

        print("\n[test] ALL ASSERTIONS PASSED")
        print("[test] Live integration test: PASS")
        return 0

    finally:
        # ---- clean shutdown: terminate server, no hung sockets/orphan processes ----
        print("\n[test] terminating server process ...")
        terminate_server(server_proc)
        print("[test] server terminated cleanly")


if __name__ == "__main__":
    sys.exit(main())
