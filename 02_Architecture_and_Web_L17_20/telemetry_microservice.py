#!/usr/bin/env python3
"""
telemetry_microservice.py
=========================
Multi-threaded Microservice: real system/GPU telemetry collector with an
SQLite persistence layer and a small HTTP REST API.

Architecture (Python Standard Library only -- zero external pip packages):

  * SQLite database  -> F:\\ai_bat\\telemetry.db
    Table  : hardware_metrics
             (id, timestamp_utc, cpu_load_or_disk_free_gb,
              gpu_temp_c, gpu_vram_free_gb)

  * Daemon background thread -> continuously samples real telemetry every
    2 seconds and safely appends records to SQLite.

  * HTTP REST server (http.server.HTTPServer) -> 127.0.0.1:8899
      GET /health            -> {"status": "UP", "service": "TelemetryEngine", "timestamp": "..."}
      GET /metrics/latest    -> latest telemetry record from SQLite as JSON

Run directly:  python telemetry_microservice.py
"""

import json
import os
import shutil
import sqlite3
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths / constants
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "telemetry.db"
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8899

DB_TABLE = "hardware_metrics"

# NVIDIA GPU telemetry is queried via nvidia-smi when the binary is available.
GPU_QUERY_ARGS = [
    "nvidia-smi",
    "--query-gpu=name,driver_version,temperature.gpu,memory.total,memory.free",
    "--format=csv,noheader,nounits",
]

# Fields persisted for a single hardware_metrics row.
_TS_FMT = "%Y-%m-%dT%H:%M:%S%z"


# ---------------------------------------------------------------------------
# SQLite persistence
# ---------------------------------------------------------------------------
_db_conn = None
_write_lock = threading.Lock()


def _init_db():
    """Create the database file and the hardware_metrics table if needed."""
    global _db_conn
    os.makedirs(BASE_DIR, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {DB_TABLE} ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "timestamp_utc TEXT NOT NULL,"
        "cpu_load_or_disk_free_gb REAL NOT NULL,"
        "gpu_temp_c REAL,"
        "gpu_vram_free_gb REAL"
        ")"
    )
    conn.commit()
    _db_conn = conn


def _write_record(record):
    """Safely insert one telemetry record into SQLite."""
    global _db_conn
    with _write_lock:
        if _db_conn is None:
            _init_db()
        cur = _db_conn.execute(
            f"INSERT INTO {DB_TABLE} "
            "(timestamp_utc, cpu_load_or_disk_free_gb, gpu_temp_c, gpu_vram_free_gb) "
            "VALUES (?, ?, ?, ?)",
            (
                record["timestamp_utc"],
                record["cpu_load_or_disk_free_gb"],
                record["gpu_temp_c"],
                record["gpu_vram_free_gb"],
            ),
        )
        _db_conn.commit()


def _fetch_latest():
    """Return the most recently inserted record as a dict, or None."""
    global _db_conn
    with _write_lock:
        if _db_conn is None:
            return None
        cur = _db_conn.execute(
            f"SELECT * FROM {DB_TABLE} ORDER BY id DESC LIMIT 1"
        )
        row = cur.fetchone()
        if row is None:
            return None
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))


# ---------------------------------------------------------------------------
# Telemetry collection (real system / GPU)
# ---------------------------------------------------------------------------
def _utc_now():
    """Current UTC time as an ISO-8601-ish string (e.g. 2026-...T...+0000)."""
    return time.strftime(_TS_FMT, time.gmtime())


def _cpu_load_normalized():
    """Normalized CPU load in [0, 1] using os.getloadavg()."""
    try:
        load1, _, _ = os.getloadavg()
    except Exception:
        return None
    try:
        n = len(os.sched_getaffinity(0))
    except Exception:
        try:
            n = os.cpu_count() or 1
        except Exception:
            n = 1
    n = max(int(n), 1)
    return round(load1 / n, 6)


def _disk_free_gb():
    """Free disk space in GB for the first available fixed drive."""
    for drive in ("F:\\", "C:\\", "D:\\"):
        try:
            usage = shutil.disk_usage(drive)
            return round(usage.free / (1024 ** 3), 2)
        except (OSError, NotADirectoryError):
            continue
    return None


def _parse_nvidia_smi(csv_text):
    """Parse nvidia-smi CSV output into a dict of GPU fields."""
    gpu = {}
    for line in csv_text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        gpu = {
            "name": parts[0],
            "driver_version": parts[1],
            "gpu_temp_c": float(parts[2]),
            "gpu_vram_total_mib": float(parts[3]),
            "gpu_vram_free_mib": float(parts[4]),
        }
    return gpu


def _gpu_telemetry():
    """Return GPU telemetry dict (or None if no nvidia-smi / no GPU)."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        proc = subprocess.run(
            GPU_QUERY_ARGS,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        gpu = _parse_nvidia_smi(proc.stdout)
        if gpu and "gpu_temp_c" in gpu:
            return gpu
    except Exception:
        return None
    return None


def collect_telemetry():
    """Collect one real telemetry sample and build a record dict."""
    cpu_load = _cpu_load_normalized()
    if cpu_load is not None:
        # cpu_load_or_disk_free_gb: prefer CPU load; fall back to disk free GB.
        cpu_or_disk = cpu_load
    else:
        cpu_or_disk = _disk_free_gb()

    gpu = _gpu_telemetry()
    if gpu is not None:
        gpu_temp_c = gpu["gpu_temp_c"]
        gpu_vram_free_gb = round(gpu["gpu_vram_free_mib"] / 1024.0, 2)
    else:
        gpu_temp_c = None
        gpu_vram_free_gb = None

    return {
        "timestamp_utc": _utc_now(),
        "cpu_load_or_disk_free_gb": cpu_or_disk,
        "gpu_temp_c": gpu_temp_c,
        "gpu_vram_free_gb": gpu_vram_free_gb,
    }


# ---------------------------------------------------------------------------
# Daemon background telemetry thread
# ---------------------------------------------------------------------------
def telemetry_daemon(stop_event):
    """Continuously sample telemetry every 2 seconds and persist it."""
    _init_db()
    interval = 2.0
    while not stop_event.is_set():
        try:
            record = collect_telemetry()
            _write_record(record)
        except Exception as exc:  # never let the daemon die
            # Log to stderr for visibility, then keep running.
            print(f"[telemetry-daemon] sample failed: {exc}", flush=True)
        stop_event.wait(interval)


# ---------------------------------------------------------------------------
# HTTP REST API
# ---------------------------------------------------------------------------
class TelemetryHandler(BaseHTTPRequestHandler):
    server_version = "TelemetryEngine/1.0"
    protocol_version = "HTTP/1.1"

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._send_json(
                {
                    "status": "UP",
                    "service": "TelemetryEngine",
                    "timestamp": _utc_now(),
                }
            )
        elif self.path == "/metrics/latest":
            record = _fetch_latest()
            if record is None:
                self._send_json({"error": "no telemetry records yet"}, status=503)
            else:
                self._send_json(record)
        else:
            self._send_json(
                {"error": "not found", "path": self.path}, status=404
            )

    # Keep the server quiet during automated testing.
    def log_message(self, fmt, *args):
        return


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------
def main():
    _init_db()
    # Perform initial synchronous collection so metrics are immediately available
    try:
        initial_record = collect_telemetry()
        _write_record(initial_record)
    except Exception as exc:
        print(f"[TelemetryEngine] initial telemetry sample notice: {exc}", flush=True)

    stop_event = threading.Event()
    daemon = threading.Thread(
        target=telemetry_daemon, args=(stop_event,), name="telemetry-daemon",
        daemon=True,
    )
    daemon.start()
    print(
        f"[TelemetryEngine] daemon started (interval=2s); "
        f"listening on http://{SERVER_HOST}:{SERVER_PORT}",
        flush=True,
    )

    httpd = HTTPServer((SERVER_HOST, SERVER_PORT), TelemetryHandler)
    httpd.daemon_threads = True
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[TelemetryEngine] interrupted by user", flush=True)
    finally:
        stop_event.set()
        httpd.shutdown()
        httpd.server_close()
        daemon.join(timeout=5)
        print("[TelemetryEngine] stopped cleanly", flush=True)


if __name__ == "__main__":
    main()
