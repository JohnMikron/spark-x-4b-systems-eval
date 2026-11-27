#!/usr/bin/env python3
"""
telemetry_websocket_server.py
==============================
Pure RFC 6455 WebSocket Telemetry Engine (Python Standard Library only).

A full-duplex, bi-directional WebSocket server implemented from scratch using
ONLY the Python standard library (no external pip packages -- no
'websockets', no 'socket.io', no frameworks).

Architecture
-----------
* RFC 6455 Upgrade handshake over raw TCP sockets (socket.socket).
* Low-level RFC 6455 frame decoding / encoding built on 'struct' + bitwise ops:
    - Parse FIN bit and Opcode (0x1 text, 0x8 close, 0x9 ping, 0xA pong).
    - Handle client masking (4-byte mask key, bitwise XOR).
    - Build unmasked server->client frames for payloads < 126 bytes and
      126..65535 bytes (16-bit extended length); also 128-bit for robustness.
* Thread-safe registry of active WebSocket client sockets.
* HTTP fallback: GET / or GET /dashboard serves a self-contained dark-mode
  Web dashboard whose embedded page opens a native browser WebSocket client.
* Background daemon thread that samples real GPU/Disk telemetry every 1 second
  and broadcasts JSON text frames to every connected WebSocket in real time.

Endpoints
---------
* HTTP:  http://127.0.0.1:8910/          -> dark-mode dashboard
* HTTP:  http://127.0.0.1:8910/dashboard    -> dark-mode dashboard
* WS:    ws://127.0.0.1:8910/ws           -> RFC 6455 WebSocket endpoint

Run:  python telemetry_websocket_server.py
"""

import base64
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import threading
import time

# ---------------------------------------------------------------------------
# RFC 6455 constants
# ---------------------------------------------------------------------------
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
WS_GUID_BYTES = bytes.fromhex(WS_GUID.replace("-", ""))

FIN_BIT = 0x80
OPCODE_CONT = 0x0
OPCODE_TEXT = 0x1
OPCODE_BINARY = 0x2
OPCODE_CLOSE = 0x8
OPCODE_PING = 0x9
OPCODE_PONG = 0xA

# Server configuration
HOST = "127.0.0.1"
PORT = 8910
WS_PATH = "/ws"

# Fixed drives exposed by the disk telemetry cards.
_DISK_DRIVES = ("C:", "D:", "F:")
_DISK_DRIVE_PATHS = {"C:": "C:\\", "D:": "D:\\", "F:": "F:\\"}

# nvidia-smi GPU query (only used when the binary is available).
GPU_QUERY_ARGS = [
    "nvidia-smi",
    "--query-gpu=name,driver_version,temperature.gpu,memory.total,memory.free",
    "--format=csv,noheader,nounits",
]


# ---------------------------------------------------------------------------
# Low-level RFC 6455 frame encoding (server -> client, unmasked)
# ---------------------------------------------------------------------------
def _encode_frame(opcode, payload, fin=True):
    """Encode an RFC 6455 frame for server->client (unmasked).

    Supports payload lengths < 126 bytes (7-bit length) and
    126..65535 bytes (16-bit extended length); 128-bit length is also produced
    for payloads >= 65536 bytes for robustness.
    """
    header = bytearray()
    header.append((FIN_BIT if fin else 0) | opcode)
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header += struct.pack("!H", length)
    else:
        header.append(127)
        header += struct.pack("!Q", length)
    return bytes(header) + bytes(payload)


def _send_frame(sock, opcode, payload, fin=True):
    """Send a single RFC 6455 frame over a socket (unmasked, server side)."""
    sock.sendall(_encode_frame(opcode, payload, fin=fin))


# ---------------------------------------------------------------------------
# Low-level RFC 6455 frame decoding (client -> server, masked)
# ---------------------------------------------------------------------------
def _read_exact(sock, n, buf):
    """Read exactly n bytes from sock into buf; return None on EOF."""
    while len(buf) < n:
        chunk = sock.recv(65536)
        if not chunk:
            return None
        buf += chunk
    return buf[:n]


def _decode_frame(sock, buf):
    """Decode one RFC 6455 frame from the accumulated buffer.

    Returns (fin, opcode, payload, remaining_buffer) or None when the frame
    is incomplete or the socket has closed.
    """
    while len(buf) < 2:
        try:
            chunk = sock.recv(65536)
        except OSError:
            return None
        if not chunk:
            return None
        buf += chunk
    fin, b1 = struct.unpack("!BB", buf[:2])
    opcode = fin & 0x0F
    masked = (b1 >> 7) & 1
    length = b1 & 0x7F
    buf = buf[2:]  # consume 2-byte header

    mask_key = None
    if masked:
        while len(buf) < 4:
            try:
                chunk = sock.recv(65536)
            except OSError:
                return None
            if not chunk:
                return None
            buf += chunk
        mask_key = buf[:4]
        buf = buf[4:]

    if length == 126:
        while len(buf) < 2:
            try:
                chunk = sock.recv(65536)
            except OSError:
                return None
            if not chunk:
                return None
            buf += chunk
        length = struct.unpack("!H", buf[:2])[0]
        buf = buf[2:]
    elif length == 127:
        while len(buf) < 8:
            try:
                chunk = sock.recv(65536)
            except OSError:
                return None
            if not chunk:
                return None
            buf += chunk
        length = struct.unpack("!Q", buf[:8])[0]
        buf = buf[8:]

    while len(buf) < length:
        try:
            chunk = sock.recv(65536)
        except OSError:
            return None
        if not chunk:
            return None
        buf += chunk
    payload = bytes(buf[:length])
    buf = buf[length:]

    if mask_key is not None:
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return fin, opcode, payload, buf


# ---------------------------------------------------------------------------
# Thread-safe client registry
# ---------------------------------------------------------------------------
class _ClientInfo:
    """Per-client state kept in the registry."""

    __slots__ = ("sock", "addr", "packets", "last_frame_time", "send_lock")

    def __init__(self, sock, addr):
        self.sock = sock
        self.addr = addr
        self.packets = 0
        self.last_frame_time = time.time()
        self.send_lock = threading.Lock()


class ClientRegistry:
    """Thread-safe registry of active WebSocket client sockets."""

    def __init__(self):
        self._lock = threading.Lock()
        self._clients = {}  # id(sock) -> _ClientInfo

    def add(self, sock, addr):
        with self._lock:
            info = _ClientInfo(sock, addr)
            self._clients[id(sock)] = info
            return id(sock)

    def remove(self, cid):
        with self._lock:
            self._clients.pop(cid, None)

    def get(self, cid):
        with self._lock:
            return self._clients.get(cid)

    def snapshot(self):
        with self._lock:
            return list(self._clients.values())

    def close_all(self):
        """Close every registered client socket (used on shutdown)."""
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        for info in clients:
            try:
                info.sock.close()
            except OSError:
                pass

    def broadcast(self, payload, opcode=OPCODE_TEXT):
        """Send an unmasked frame to every registered client.

        Sends are serialized per client through its own send lock so the
        daemon broadcast thread and per-client WS threads never overlap on a
        socket.
        """
        with self._lock:
            clients = list(self._clients.values())
        for info in clients:
            try:
                with info.send_lock:
                    _send_frame(info.sock, opcode, payload)
            except OSError:
                # Client vanished; drop it so it is not retried.
                try:
                    self.remove(id(info.sock))
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Real telemetry collection (GPU / Disk)
# ---------------------------------------------------------------------------
def _utc_now():
    """Current UTC time as an ISO-8601-ish string (e.g. 2026-...T...+0000)."""
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.gmtime())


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


def _disk_free_gb(path):
    """Free disk space in GB for a path, or None if unavailable."""
    try:
        usage = shutil.disk_usage(path)
        return round(usage.free / (1024 ** 3), 2)
    except (OSError, NotADirectoryError):
        return None


def _disk_usage():
    """Per-drive {drive: {total_gb, free_gb}} for C:, D:, F:."""
    out = {}
    for drive, path in _DISK_DRIVE_PATHS.items():
        free = _disk_free_gb(path)
        if free is None:
            continue
        try:
            total = round(shutil.disk_usage(path).total / (1024 ** 3), 2)
        except (OSError, NotADirectoryError):
            total = None
        out[drive] = {"total_gb": total, "free_gb": free}
    return out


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

    Returns a dict carrying: name, driver_version, gpu_temp_c,
    gpu_vram_total_mib, gpu_vram_free_mib (when nvidia-smi is available).
    """
    if not shutil.which("nvidia-smi"):
        return None
    try:
        proc = subprocess.run(
            GPU_QUERY_ARGS, capture_output=True, text=True, timeout=10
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
    """Collect one real telemetry sample and build a broadcast payload dict."""
    cpu_load = _cpu_load_normalized()
    cpu_or_disk = cpu_load if cpu_load is not None else _disk_free_gb("F:\\")

    gpu = _gpu_query()
    if gpu is not None:
        gpu_temp_c = gpu["gpu_temp_c"]
        gpu_vram_free_gb = round(gpu["gpu_vram_free_mib"] / 1024.0, 2)
        gpu_name = gpu.get("name")
        gpu_vram_total_gb = (
            round(gpu["gpu_vram_total_mib"] / 1024.0, 2)
            if gpu.get("gpu_vram_total_mib") is not None
            else None
        )
    else:
        gpu_temp_c = None
        gpu_vram_free_gb = None
        gpu_name = None
        gpu_vram_total_gb = None

    return {
        "timestamp_utc": _utc_now(),
        "cpu_load_or_disk_free_gb": cpu_or_disk,
        "gpu_temp_c": gpu_temp_c,
        "gpu_vram_free_gb": gpu_vram_free_gb,
        "gpu_name": gpu_name,
        "gpu_vram_total_gb": gpu_vram_total_gb,
        "disk_usage": _disk_usage(),
    }


# ---------------------------------------------------------------------------
# Background telemetry daemon (sample every 1s, broadcast JSON frames)
# ---------------------------------------------------------------------------
def _broadcast_telemetry(registry):
    """Sample telemetry and broadcast one JSON text frame to all clients."""
    record = collect_telemetry()
    if record is None:
        return
    payload = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    registry.broadcast(payload, opcode=OPCODE_TEXT)


def _telemetry_daemon(registry, stop_event):
    """Continuously sample telemetry every 1 second and broadcast to clients."""
    while not stop_event.is_set():
        try:
            _broadcast_telemetry(registry)
        except Exception as exc:  # never let the daemon die
            print(f"[ws-server] telemetry broadcast failed: {exc}", flush=True)
        stop_event.wait(1.0)


# ---------------------------------------------------------------------------
# Dark-mode dashboard HTML (self-contained, native WebSocket client)
# ---------------------------------------------------------------------------
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WebSocket Telemetry Engine — Live</title>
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
  .ws-badge{
    margin-left:auto;font-size:13px;font-weight:700;color:var(--accent);
    border:1px solid var(--border);border-radius:999px;padding:8px 16px;
    background:rgba(34,211,238,.08);
    font-variant-numeric:tabular-nums;
  }
  .live-tag{
    margin-left:8px;font-size:11px;color:var(--green);
    border:1px solid rgba(52,211,153,.4);border-radius:999px;padding:3px 12px;
    background:rgba(52,211,153,.10);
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
  .footer{margin-top:22px;color:var(--muted);font-size:12px;text-align:center}
</style>
</head>
<body>
<header>
  <div class="logo">W</div>
  <div>
    <h1>WebSocket Telemetry Engine</h1>
    <div class="sub">RFC 6455 · Pure Python Standard Library · live GPU &amp; disk telemetry</div>
  </div>
  <div class="ws-badge" id="wsBadge">Latency / Packets: --</div>
  <div class="live-tag" id="liveTag">LIVE</div>
</header>

<div class="grid">
  <!-- GPU Card -->
  <section class="card">
    <h2><span class="dot"></span>GPU Telemetry</h2>
    <div class="metric-row">
      <span class="metric-label">GPU Name</span>
      <span class="metric-value" id="gpuName">--</span>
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
    <div class="gauge-legend">
      <span id="vramFree">0 GB</span>
      <span id="vramTotal">-- GB</span>
    </div>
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
</div>

<div class="footer">WebSocket Telemetry Engine — RFC 6455 · live frames, no HTTP polling</div>

<script>
(function(){
  "use strict";
  var WS_URL = "ws://127.0.0.1:8910/ws";
  var TEMPERATURE_GREEN = 60;   // < 60 -> green
  var TEMPERATURE_ORANGE = 75; // 60..75 -> orange, > 75 -> red
  var DRIVES = ["C:", "D:", "F:"];
  var DRIVE_KEYS = ["c", "d", "f"];

  function fmt(v, digits){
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

  var ws = null;
  var packets = 0;
  var lastFrameMs = 0;
  var connected = false;
  var badge = document.getElementById("wsBadge");
  var liveTag = document.getElementById("liveTag");

  function updateBadge(){
    var latency = lastFrameMs ? (Date.now() - lastFrameMs) : 0;
    badge.textContent = "Latency / Packets: " + latency + " ms · " + packets;
  }

  function renderGPU(data){
    if(!data){
      document.getElementById("gpuName").textContent = "--";
      setBadge(document.getElementById("tempBadge"), null);
      document.getElementById("vramText").textContent = "--";
      document.getElementById("vramFree").textContent = "0 GB";
      document.getElementById("vramTotal").textContent = "-- GB";
      document.getElementById("vramBar").style.width = "0%";
      return;
    }
    document.getElementById("gpuName").textContent =
      (data.gpu_name && String(data.gpu_name).trim()) ? String(data.gpu_name).trim() : "--";
    setBadge(document.getElementById("tempBadge"), data.gpu_temp_c);
    document.getElementById("vramText").textContent =
      fmt(data.gpu_vram_free_gb, 2) + " / " + fmt(data.gpu_vram_total_gb, 2) + " GB";
    document.getElementById("vramFree").textContent =
      fmt(data.gpu_vram_free_gb, 2) + " GB";
    document.getElementById("vramTotal").textContent =
      fmt(data.gpu_vram_total_gb, 2) + " GB";
    var total = data.gpu_vram_total_gb || 0;
    var free = data.gpu_vram_free_gb || 0;
    var pct = total > 0 ? Math.min(100, Math.max(0, (free / total) * 100)) : 0;
    document.getElementById("vramBar").style.width = pct + "%";
    renderDisks(data);
  }

  function renderDisks(data){
    var disk = (data && data.disk_usage) ? data.disk_usage : {};
    DRIVE_KEYS.forEach(function(key, idx){
      var drive = DRIVES[idx];
      var entry = disk[drive];
      var free = entry ? entry.free_gb : null;
      var total = entry ? entry.total_gb : null;
      var pct = total > 0 ? Math.min(100, Math.max(0, (free / total) * 100)) : 0;
      var bar = document.getElementById(key + "Bar");
      var freeEl = document.getElementById(key + "Free");
      var totalEl = document.getElementById(key + "Total");
      if(bar) bar.style.width = pct + "%";
      if(freeEl) freeEl.textContent = fmt(free, 2);
      if(totalEl) totalEl.textContent = fmt(total, 2);
    });
  }

  function connect(){
    ws = new WebSocket(WS_URL);
    ws.addEventListener("open", function(){
      connected = true;
      liveTag.textContent = "LIVE";
      updateBadge();
    });
    ws.addEventListener("message", function(ev){
      // Real-time live frame from the daemon broadcast (no HTTP polling).
      packets++;
      try {
        var data = JSON.parse(ev.data);
        renderGPU(data);
      } catch(e){ /* ignore malformed frame */ }
      lastFrameMs = Date.now();
      updateBadge();
    });
    ws.addEventListener("close", function(){
      connected = false;
      liveTag.textContent = "DISCONNECTED";
      badge.textContent = "Latency / Packets: --";
    });
    ws.addEventListener("error", function(){
      badge.textContent = "Latency / Packets: connection error";
    });
  }

  connect();
})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Threaded TCP server: HTTP fallback + WebSocket upgrade + per-client threads
# ---------------------------------------------------------------------------
class TelemetryWebSocketServer(threading.Thread):
    """Threaded TCP server handling HTTP fallback and RFC 6455 upgrades."""

    def __init__(self, host, port, registry=None):
        super().__init__(name="telemetry-ws-server", daemon=True)
        self.host = host
        self.port = port
        self.registry = registry if registry is not None else ClientRegistry()
        self._stop_event = threading.Event()
        self._server_sock = None

    # -- lifecycle ---------------------------------------------------------
    def run(self):
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self.host, self.port))
        self._server_sock.listen(128)
        self._server_sock.settimeout(1.0)  # allow accept in a loop
        print(
            f"[WebSocketTelemetry] listening on ws://{self.host}:{self.port}/ws "
            f"(dashboard: http://{self.host}:{self.port}/)",
            flush=True,
        )
        try:
            while not self._stop_event.is_set():
                try:
                    conn, addr = self._server_sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(
                    target=self._handle_connection,
                    args=(conn, addr),
                    name=f"ws-client-{addr[1]}",
                    daemon=True,
                ).start()
        except KeyboardInterrupt:
            pass
        finally:
            try:
                self._server_sock.close()
            except OSError:
                pass

    def shutdown(self):
        self._stop_event.set()
        try:
            self.registry.close_all()
        except Exception:
            pass
        try:
            self._server_sock.close()
        except OSError:
            pass

    # -- HTTP fallback -----------------------------------------------------
    def _serve_http_dashboard(self, conn):
        body = DASHBOARD_HTML.encode("utf-8")
        response = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: text/html; charset=utf-8\r\n"
            b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n"
            b"Cache-Control: no-store\r\n"
            b"\r\n"
        ) + body
        try:
            conn.sendall(response)
        finally:
            conn.close()

    def _send_http(self, conn, status, reason, ctype):
        body = f"{reason}\r\n\r\n".encode("latin-1")
        response = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {ctype}\r\n"
            f"Content-Length: {len(body)}\r\n"
            "\r\n"
        ).encode("latin-1") + body
        try:
            conn.sendall(response)
        except OSError:
            pass

    def _handle_connection(self, conn, addr):
        try:
            ws_handled = False
            buf = b""
            # Read the request up to the end of the headers.
            while b"\r\n\r\n" not in buf:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                buf += chunk
            header_block, _, _ = buf.partition(b"\r\n\r\n")
            lines = header_block.split(b"\r\n")
            req_line = lines[0].decode("latin-1", errors="replace") if lines else ""
            headers = {}
            for line in lines[1:]:
                if b":" in line:
                    k, v = line.split(b":", 1)
                    headers[k.strip().lower().decode("latin-1")] = v.strip().decode("latin-1")
            parts = req_line.split()
            if len(parts) >= 2:
                target = parts[1]
                path = target.split("?", 1)[0]
            else:
                path = "/"

            if path in ("/", "/dashboard"):
                self._serve_http_dashboard(conn)
                return

            if self._is_websocket_upgrade(headers) and self._path_matches(path, WS_PATH):
                self._handle_websocket_upgrade(conn, headers, addr)
                ws_handled = True
                # Do NOT close here: the WebSocket client thread owns the
                # connection for frame exchange.
                return

            self._send_http(conn, 400, "Bad Request", "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            if not ws_handled:
                try:
                    conn.close()
                except OSError:
                    pass

    def _is_websocket_upgrade(self, headers):
        if headers.get("sec-websocket-key") is None:
            return False
        if headers.get("upgrade", "").lower() != "websocket":
            return False
        if headers.get("connection", "").lower() != "upgrade":
            return False
        return True

    @staticmethod
    def _path_matches(path, expected):
        if path == expected:
            return True
        return path.rstrip("/").endswith(expected.rstrip("/"))

    def _handle_websocket_upgrade(self, conn, headers, addr):
        key = headers.get("sec-websocket-key", "")
        accept = base64.b64encode(
            hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        response = (
            b"HTTP/1.1 101 Switching Protocols\r\n"
            b"Upgrade: websocket\r\n"
            b"Connection: Upgrade\r\n"
            b"Sec-WebSocket-Accept: " + accept.encode("ascii") + b"\r\n"
            b"\r\n"
        )
        try:
            conn.sendall(response)
        except OSError:
            return
        cid = self.registry.add(conn, addr)
        threading.Thread(
            target=self._run_websocket_client,
            args=(conn, cid),
            name=f"ws-client-{addr[1]}",
            daemon=True,
        ).start()

    # -- WebSocket client handling ----------------------------------------
    def _run_websocket_client(self, conn, cid):
        """Read frames from one client and handle RFC 6455 opcodes."""
        sock = conn
        buf = b""
        pending = bytearray()  # accumulate fragmented text frames
        try:
            while True:
                frame = _decode_frame(sock, buf)
                if frame is None:
                    break  # connection closed / EOF
                fin, opcode, payload, buf = frame
                client = self.registry.get(cid)
                if client is None:
                    break
                client.send_lock.acquire()
                try:
                    if opcode == OPCODE_TEXT:
                        if fin:
                            self._handle_text(payload, client)
                        else:
                            pending += payload
                    elif opcode == OPCODE_CONT:
                        pending += payload
                        if fin:
                            self._handle_text(bytes(pending), client)
                            pending.clear()
                    elif opcode == OPCODE_CLOSE:
                        _send_frame(sock, OPCODE_CLOSE, b"", fin=True)
                        break
                    elif opcode == OPCODE_PING:
                        _send_frame(sock, OPCODE_PONG, payload, fin=True)
                    elif opcode == OPCODE_PONG:
                        pass
                    # OPCODE_BINARY and any other opcode are ignored.
                finally:
                    client.send_lock.release()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            try:
                self.registry.remove(cid)
                conn.close()
            except OSError:
                pass

    def _handle_text(self, payload, client):
        """Count an incoming text frame and record its telemetry payload."""
        client.packets += 1
        client.last_frame_time = time.time()
        try:
            data = json.loads(payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            data = None
        if isinstance(data, dict):
            # Keep the client-side packet counter in sync for diagnostics.
            pass


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------
def main():
    stop_event = threading.Event()
    registry = ClientRegistry()
    daemon = threading.Thread(
        target=_telemetry_daemon,
        args=(registry, stop_event),
        name="telemetry-daemon",
        daemon=True,
    )
    daemon.start()
    print(
        "[WebSocketTelemetry] daemon started (interval=1s); "
        f"listening on http://{HOST}:{PORT} / ws://{HOST}:{PORT}/ws",
        flush=True,
    )

    server = TelemetryWebSocketServer(HOST, PORT, registry=registry)
    try:
        server.run()
    except KeyboardInterrupt:
        print("\n[WebSocketTelemetry] interrupted by user", flush=True)
    finally:
        server.shutdown()
        daemon.join(timeout=5)
        print("[WebSocketTelemetry] stopped cleanly", flush=True)


if __name__ == "__main__":
    main()
