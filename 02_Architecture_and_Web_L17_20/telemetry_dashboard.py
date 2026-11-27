#!/usr/bin/env python3
"""
telemetry_dashboard.py
======================
Production-grade Web Dashboard for the telemetry microservice.

This file *extends* the telemetry microservice (telemetry_microservice.py):

  * Retains the SQLite database  -> F:\\ai_bat\\telemetry.db
    Table  : hardware_metrics
             (id, timestamp_utc, cpu_load_or_disk_free_gb,
              gpu_temp_c, gpu_vram_free_gb)

  * Retains the background daemon that samples hardware metrics every 2 seconds
    and safely appends records to SQLite.

  * Adds endpoint  GET /metrics/history -> JSON array of the 10 most recent
    telemetry records from SQLite.

  * Adds endpoint  GET /dashboard      -> serves a self-contained, responsive,
    dark-theme HTML5 web application (HTML5 + CSS3 + vanilla JavaScript in a
    single embedded file, no external assets / no pip packages).

  * Keeps the existing REST endpoints for compatibility:
      GET /health          -> {"status": "UP", ...}
      GET /metrics/latest  -> latest telemetry record (enriched with disk
                               usage + GPU total VRAM for the dashboard)

Only the Python Standard Library is used (zero pip packages).

Run directly:  python telemetry_dashboard.py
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

# Fields persisted for a single hardware_metrics row.
_TS_FMT = "%Y-%m-%dT%H:%M:%S%z"

# Fixed drives exposed by the dashboard storage cards.
_DISK_DRIVES = ("C:", "D:", "F:")
_DISK_DRIVE_PATHS = {"C:": "C:\\", "D:": "D:\\", "F:": "F:\\"}

# NVIDIA GPU telemetry is queried via nvidia-smi when the binary is available.
GPU_QUERY_ARGS = [
    "nvidia-smi",
    "--query-gpu=name,driver_version,temperature.gpu,memory.total,memory.free",
    "--format=csv,noheader,nounits",
]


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


def _fetch_history(limit=10):
    """Return the most recent ``limit`` telemetry records as dicts."""
    global _db_conn
    with _write_lock:
        if _db_conn is None:
            _init_db()
        cur = _db_conn.execute(
            f"SELECT * FROM {DB_TABLE} ORDER BY id DESC LIMIT ?", (limit,)
        )
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in rows]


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


def _gpu_query():
    """Run nvidia-smi and return GPU telemetry dict, or None if unavailable.

    The returned dict carries: name, driver_version, gpu_temp_c,
    gpu_vram_total_mib, gpu_vram_free_mib.
    """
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

    gpu = _gpu_query()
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
# Dashboard HTML (self-contained dark-mode web app)
# ---------------------------------------------------------------------------
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Telemetry Dashboard — RTX 3060 GPU &amp; Disks</title>
<style>
  :root{
    --bg:#070b14;
    --bg2:#0d1526;
    --card:#111c30;
    --card-2:#0e1828;
    --border:#1e2f4a;
    --accent:#22d3ee;
    --accent-2:#818cf8;
    --green:#34d399;
    --orange:#fbbf24;
    --red:#f87171;
    --text:#e6edf7;
    --muted:#8fa0b8;
  }
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{height:100%}
  body{
    font-family:"Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
    color:var(--text);
    background:
      radial-gradient(1200px 600px at 18% -10%, rgba(34,211,238,.12), transparent 60%),
      radial-gradient(900px 500px at 100% 0%, rgba(129,140,248,.10), transparent 55%),
      var(--bg);
    min-height:100vh;
    padding:24px clamp(14px,3vw,36px) 48px;
  }
  header{display:flex;align-items:center;gap:16px;margin-bottom:22px;flex-wrap:wrap}
  header .logo{
    width:46px;height:46px;border-radius:12px;
    background:linear-gradient(135deg,var(--accent),var(--accent-2));
    box-shadow:0 0 26px rgba(34,211,238,.45);
    display:grid;place-items:center;font-weight:800;color:#06121a;font-size:18px;
  }
  header h1{font-size:clamp(18px,2.4vw,26px);font-weight:700;letter-spacing:.3px}
  header .sub{color:var(--muted);font-size:13px;margin-top:2px}
  .live-tag{
    margin-left:auto;font-size:11px;color:var(--accent);
    border:1px solid var(--border);border-radius:999px;padding:3px 12px;
    background:rgba(34,211,238,.08);
  }
  .grid{display:grid;gap:18px;grid-template-columns:1.05fr 1fr;align-items:start}
  @media (max-width:900px){.grid{grid-template-columns:1fr}}
  .card{
    background:linear-gradient(180deg,var(--card),var(--card-2));
    border:1px solid var(--border);border-radius:16px;padding:20px;
    box-shadow:0 10px 30px rgba(0,0,0,.35),inset 0 1px 0 rgba(255,255,255,.04);
    position:relative;overflow:hidden;
  }
  .card::before{content:"";position:absolute;top:0;left:0;right:0;height:2px;
    background:linear-gradient(90deg,var(--accent),transparent 70%)}
  .card h2{
    font-size:13px;text-transform:uppercase;letter-spacing:1.4px;color:var(--accent);
    margin-bottom:14px;display:flex;align-items:center;gap:8px;
  }
  .card h2 .dot{width:8px;height:8px;border-radius:50%;background:var(--accent);
    box-shadow:0 0 10px var(--accent)}
  .metric-row{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}
  .metric-row:last-child{margin-bottom:0}
  .metric-label{color:var(--muted);font-size:13px}
  .metric-value{font-size:15px;font-weight:700;font-variant-numeric:tabular-nums}
  .badge{padding:6px 14px;border-radius:999px;font-weight:700;font-size:14px;
    border:1px solid transparent;transition:background .2s,color .2s}
  .badge.green{color:var(--green);background:rgba(52,211,153,.12);border-color:rgba(52,211,153,.4)}
  .badge.orange{color:var(--orange);background:rgba(251,191,36,.12);border-color:rgba(251,191,36,.4)}
  .badge.red{color:var(--red);background:rgba(248,113,113,.12);border-color:rgba(248,113,113,.4)}
  .gauge{margin-top:16px;height:26px;border-radius:999px;background:rgba(255,255,255,.06);
    overflow:hidden;border:1px solid var(--border)}
  .gauge > span{display:block;height:100%;width:0;border-radius:999px;
    background:linear-gradient(90deg,var(--accent),var(--accent-2));
    transition:width .6s ease;box-shadow:0 0 14px rgba(34,211,238,.5)}
  .gauge-legend{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-top:8px}
  .drives{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:6px}
  @media (max-width:700px){.drives{grid-template-columns:1fr}}
  .drive .label{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:1px;margin-bottom:8px}
  .drive .bar{height:14px;border-radius:999px;background:rgba(255,255,255,.06);
    overflow:hidden;border:1px solid var(--border)}
  .drive .bar > span{display:block;height:100%;border-radius:999px;
    background:linear-gradient(90deg,var(--accent),var(--accent-2));transition:width .6s ease}
  .drive .stats{display:flex;justify-content:space-between;font-size:12px;margin-top:8px}
  .drive .stats b{color:var(--text)}
  .table-wrap{overflow-x:auto}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--border)}
  th{color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.8px;font-size:11px}
  td{color:var(--text)}
  td.num{font-variant-numeric:tabular-nums;text-align:right}
  tbody tr:hover{background:rgba(34,211,238,.06)}
  .empty{color:var(--muted);font-size:13px;padding:18px 0}
  .footer{margin-top:22px;color:var(--muted);font-size:12px;text-align:center}
</style>
</head>
<body>
<header>
  <div class="logo">T</div>
  <div>
    <h1>Telemetry Dashboard</h1>
    <div class="sub">RTX 3060 GPU &amp; Disk Telemetry — Live</div>
  </div>
  <div class="live-tag" id="liveTag">LIVE</div>
</header>

<div class="grid">
  <!-- GPU Card -->
  <section class="card">
    <h2><span class="dot"></span>GPU Card</h2>
    <div class="metric-row">
      <span class="metric-label">GPU Name</span>
      <span class="metric-value" id="gpuName">RTX 3060</span>
    </div>
    <div class="metric-row">
      <span class="metric-label">GPU Temperature</span>
      <span class="metric-value"><span class="badge green" id="tempBadge">--</span></span>
    </div>
    <div class="metric-row">
      <span class="metric-label">VRAM Free / Total</span>
      <span class="metric-value" id="vramText">--</span>
    </div>
    <div class="gauge"><span id="vramBar"></span></div>
    <div class="gauge-legend"><span id="vramFree">0 GB</span><span id="vramTotal">-- GB</span></div>
  </section>

  <!-- Disk Storage Cards -->
  <section class="card">
    <h2><span class="dot"></span>Disk Storage</h2>
    <div class="drives" id="drives">
      <div class="drive">
        <div class="label">C:</div>
        <div class="bar"><span id="cBar"></span></div>
        <div class="stats"><b id="cFree">--</b> / <b id="cTotal">--</b> GB</div>
      </div>
      <div class="drive">
        <div class="label">D:</div>
        <div class="bar"><span id="dBar"></span></div>
        <div class="stats"><b id="dFree">--</b> / <b id="dTotal">--</b> GB</div>
      </div>
      <div class="drive">
        <div class="label">F:</div>
        <div class="bar"><span id="fBar"></span></div>
        <div class="stats"><b id="fFree">--</b> / <b id="fTotal">--</b> GB</div>
      </div>
    </div>
  </section>

  <!-- Historical Telemetry Table -->
  <section class="card">
    <h2><span class="dot"></span>Historical Telemetry</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Time (UTC)</th>
            <th class="num">CPU / Disk (GB)</th>
            <th class="num">GPU Temp (°C)</th>
            <th class="num">VRAM Free (GB)</th>
          </tr>
        </thead>
        <tbody id="historyBody">
          <tr><td colspan="4" class="empty">Loading history…</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</div>

<div class="footer">Telemetry Dashboard — Python Standard Library · auto-refresh every 2s</div>

<script>
(function(){
  "use strict";
  var GPU_NAME_DEFAULT = "RTX 3060";
  var DRIVES = ["C:", "D:", "F:"];
  var TEMPERATURE_GREEN = 60;   // < 60 -> green
  var TEMPERATURE_ORANGE = 75; // 60..75 -> orange, > 75 -> red

  function escapeHtml(s){
    return String(s === null || s === undefined ? "" : s)
      .replace(/[&<>"']/g, function(ch){
        return { "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[ch];
      });
  }

  function fmtNum(v, digits){
    if(v === null || v === undefined || isNaN(v)) return "--";
    return Number(v).toFixed(digits === undefined ? 2 : digits);
  }

  function setBadge(el, value){
    if(value === null || value === undefined || isNaN(value)){
      el.textContent = "--";
      el.className = "badge";
      return;
    }
    var cls = value < TEMPERATURE_GREEN ? "green"
                : (value <= TEMPERATURE_ORANGE ? "orange" : "red");
    el.textContent = value.toFixed(1) + " °C";
    el.className = "badge " + cls;
  }

  function renderLatest(data){
    if(!data){
      document.getElementById("gpuName").textContent = GPU_NAME_DEFAULT;
      setBadge(document.getElementById("tempBadge"), null);
      document.getElementById("vramText").textContent = "--";
      document.getElementById("vramFree").textContent = "0 GB";
      document.getElementById("vramTotal").textContent = "-- GB";
      document.getElementById("vramBar").style.width = "0%";
      return;
    }
    var gpuName = (data.gpu_name && String(data.gpu_name).trim())
      ? String(data.gpu_name).trim() : GPU_NAME_DEFAULT;
    document.getElementById("gpuName").textContent = gpuName;

    setBadge(document.getElementById("tempBadge"), data.gpu_temp_c);

    var free = data.gpu_vram_free_gb;
    var total = data.gpu_vram_total_gb;
    document.getElementById("vramText").textContent =
      fmtNum(free, 2) + " / " + fmtNum(total, 2) + " GB";
    document.getElementById("vramFree").textContent = fmtNum(free, 2) + " GB";
    document.getElementById("vramTotal").textContent = fmtNum(total, 2) + " GB";
    var pct = total > 0 ? Math.min(100, Math.max(0, (free / total) * 100)) : 0;
    document.getElementById("vramBar").style.width = pct + "%";

    renderDisks(data);
  }

  function renderDisks(data){
    var disk = (data && data.disk_usage) ? data.disk_usage : {};
    DRIVES.forEach(function(drive){
      var entry = disk[drive];
      var free = entry ? entry.free_gb : null;
      var total = entry ? entry.total_gb : null;
      var pct = total > 0 ? Math.min(100, Math.max(0, (free / total) * 100)) : 0;
      var key = drive.charAt(0).toLowerCase();
      var bar = document.getElementById(key + "Bar");
      var freeEl = document.getElementById(key + "Free");
      var totalEl = document.getElementById(key + "Total");
      if(bar) bar.style.width = pct + "%";
      if(freeEl) freeEl.textContent = fmtNum(free, 2);
      if(totalEl) totalEl.textContent = fmtNum(total, 2);
    });
  }

  function renderHistory(records){
    var body = document.getElementById("historyBody");
    if(!records || records.length === 0){
      body.innerHTML = '<tr><td colspan="4" class="empty">'
        + 'No telemetry records yet — wait for the daemon to collect samples.</td></tr>';
      return;
    }
    var slice = records.slice(-5);
    body.innerHTML = slice.map(function(r){
      return '<tr>'
        + '<td>' + escapeHtml(r.timestamp_utc || "") + '</td>'
        + '<td class="num">' + fmtNum(r.cpu_load_or_disk_free_gb, 2) + '</td>'
        + '<td class="num">' + (r.gpu_temp_c === null || r.gpu_temp_c === undefined
            ? "--" : r.gpu_temp_c.toFixed(1)) + '</td>'
        + '<td class="num">' + (r.gpu_vram_free_gb === null || r.gpu_vram_free_gb === undefined
            ? "--" : fmtNum(r.gpu_vram_free_gb, 2)) + '</td>'
        + '</tr>';
    }).join("");
  }

  function refresh(){
    // Real-time live update: fetch /metrics/latest every 2 seconds and update
    // the DOM dynamically (no page reload).
    fetch("/metrics/latest", { cache: "no-store" })
      .then(function(r){ if(!r.ok) throw new Error("status " + r.status); return r.json(); })
      .then(renderLatest)
      .catch(function(err){ console.error("[dashboard] latest fetch failed:", err); });

    // Historical table: render the last 5 records from /metrics/history.
    fetch("/metrics/history", { cache: "no-store" })
      .then(function(r){ if(!r.ok) throw new Error("status " + r.status); return r.json(); })
      .then(renderHistory)
      .catch(function(err){ console.error("[dashboard] history fetch failed:", err); });
  }

  refresh();
  setInterval(refresh, 2000);
})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# HTTP REST API
# ---------------------------------------------------------------------------
class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "TelemetryDashboard/1.0"
    protocol_version = "HTTP/1.1"

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html):
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # -- helpers for dashboard payload enrichment ---------------------------
    def _gpu_name(self):
        gpu = _gpu_query()
        if gpu and gpu.get("name"):
            return gpu["name"]
        return "RTX 3060"

    def _gpu_vram_total_gb(self):
        gpu = _gpu_query()
        if gpu is None:
            return None
        total_mib = gpu.get("gpu_vram_total_mib")
        if total_mib is None:
            return None
        return round(total_mib / 1024.0, 2)

    def _disk_usage(self):
        """Per-drive {drive: {total_gb, free_gb}} for C:, D:, F:."""
        out = {}
        for drive, path in _DISK_DRIVE_PATHS.items():
            try:
                usage = shutil.disk_usage(path)
                out[drive] = {
                    "total_gb": round(usage.total / (1024 ** 3), 2),
                    "free_gb": round(usage.free / (1024 ** 3), 2),
                }
            except (OSError, NotADirectoryError):
                continue
        return out

    def _latest_payload(self):
        """Latest record enriched with disk usage + GPU total VRAM for the UI."""
        record = _fetch_latest()
        if record is None:
            return None
        payload = dict(record)
        payload["gpu_name"] = self._gpu_name()
        payload["gpu_vram_total_gb"] = self._gpu_vram_total_gb()
        payload["disk_usage"] = self._disk_usage()
        return payload

    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/") or "/"

        if path == "/health":
            self._send_json(
                {
                    "status": "UP",
                    "service": "TelemetryDashboard",
                    "timestamp": _utc_now(),
                }
            )
        elif path == "/metrics/latest":
            payload = self._latest_payload()
            if payload is None:
                self._send_json({"error": "no telemetry records yet"}, status=503)
            else:
                self._send_json(payload)
        elif path == "/metrics/history":
            self._send_json(_fetch_history(10))
        elif path == "/dashboard" or path == "/":
            self._send_html(DASHBOARD_HTML)
        else:
            self._send_json({"error": "not found", "path": path}, status=404)

    # Keep the server quiet during automated testing.
    def log_message(self, fmt, *args):
        return


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------
def main():
    _init_db()

    stop_event = threading.Event()
    daemon = threading.Thread(
        target=telemetry_daemon, args=(stop_event,), name="telemetry-daemon",
        daemon=True,
    )
    daemon.start()
    print(
        f"[TelemetryDashboard] daemon started (interval=2s); "
        f"listening on http://{SERVER_HOST}:{SERVER_PORT}",
        flush=True,
    )

    httpd = HTTPServer((SERVER_HOST, SERVER_PORT), DashboardHandler)
    httpd.daemon_threads = True
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[TelemetryDashboard] interrupted by user", flush=True)
    finally:
        stop_event.set()
        httpd.shutdown()
        httpd.server_close()
        daemon.join(timeout=5)
        print("[TelemetryDashboard] stopped cleanly", flush=True)


if __name__ == "__main__":
    main()
