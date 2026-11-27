#!/usr/bin/env python3
"""
test_websocket_telemetry.py
============================
Autonomous live integration test for telemetry_websocket_server.py.

Launches the WebSocket server as a subprocess, then performs real RFC 6455
client operations over raw TCP sockets (raw socket.socket):

  1. Connect via a raw socket to 127.0.0.1:8910.
  2. Send a valid RFC 6455 HTTP Upgrade request (GET /ws ...).
  3. Verify the HTTP 101 Switching Protocols status line and the
     Sec-WebSocket-Accept header (computed with sha1 + base64 over the RFC
     GUID "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").
  4. Receive and decode at least 2 consecutive live WebSocket text frames,
     asserting each is a valid JSON telemetry payload.
  5. Send an opcode 0x8 (Close) frame, gracefully disconnect, and terminate
     the server process cleanly.

Only the Python Standard Library is used.
"""

import base64
import hashlib
import json
import os
import socket
import subprocess
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_PATH = os.path.join(BASE_DIR, "telemetry_websocket_server.py")

HOST = "127.0.0.1"
PORT = 8910
WS_PATH = "/ws"

# RFC 6455 opcodes used by the test.
OPCODE_TEXT = 0x1
OPCODE_CLOSE = 0x8

# RFC 6455 GUID used to compute Sec-WebSocket-Accept.
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def compute_accept(key):
    """RFC 6455 Sec-WebSocket-Accept = base64(sha1(key + GUID))."""
    return base64.b64encode(
        hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
    ).decode("ascii")


def recv_exact(sock, n, buf):
    """Read exactly n bytes from sock into buf; None on EOF."""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf[:n]


def read_frame(sock, buf):
    """Read one RFC 6455 frame (client side).

    Returns (fin, opcode, payload, remaining_buffer) or None on EOF/incomplete.
    """
    while len(buf) < 2:
        chunk = sock.recv(4096)
        if not chunk:
            return None
        buf += chunk
    fin, b1 = struct_unpack(buf[:2])
    opcode = fin & 0x0F
    masked = (b1 >> 7) & 1
    length = b1 & 0x7F
    buf = buf[2:]  # consume 2-byte header

    mask_key = None
    if masked:
        while len(buf) < 4:
            chunk = sock.recv(4096)
            if not chunk:
                return None
            buf += chunk
        mask_key = buf[:4]
        buf = buf[4:]

    if length == 126:
        while len(buf) < 2:
            chunk = sock.recv(4096)
            if not chunk:
                return None
            buf += chunk
        length = (buf[0] << 8) | buf[1]
        buf = buf[2:]
    elif length == 127:
        while len(buf) < 8:
            chunk = sock.recv(4096)
            if not chunk:
                return None
            buf += chunk
        length = int.from_bytes(buf[:8], "big")
        buf = buf[8:]

    while len(buf) < length:
        chunk = sock.recv(4096)
        if not chunk:
            return None
        buf += chunk
    payload = bytes(buf[:length])
    buf = buf[length:]

    if mask_key is not None:
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return fin, opcode, payload, buf


def struct_unpack(data):
    """Minimal struct.unpack wrapper used by the test's frame reader."""
    import struct

    return struct.unpack("!BB", data)


def encode_close_frame():
    """RFC 6455 close frame (masked, as a client must send it)."""
    header = bytearray()
    header.append(0x80 | OPCODE_CLOSE)          # FIN + opcode 0x8
    header.append(0x80 | 0)                      # masked, length 0
    header += bytes([0x00, 0x00, 0x00, 0x00])   # 4-byte mask key
    return bytes(header)


def build_upgrade_request(key):
    """Valid RFC 6455 HTTP Upgrade request for the WebSocket endpoint."""
    return (
        f"GET {WS_PATH} HTTP/1.1\r\n"
        f"Host: {HOST}:{PORT}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    )


def http_get(url):
    """Perform a GET request and return (status, raw_text, content_type)."""
    try:
        with socket.create_connection((HOST, PORT), timeout=5) as sock:
            sock.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n"
                          % (url, HOST)).encode())
            data = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk
    except OSError:
        return -1, None, ""
    text = data.decode("utf-8", errors="replace")
    head, _, _ = text.partition("\r\n\r\n")
    status = 0
    for line in head.split("\r\n"):
        if line.lower().startswith("http/"):
            status = int(line.split(" ", 2)[1])
            break
    ctype = ""
    for line in head.split("\r\n")[1:]:
        if line.lower().startswith("content-type:"):
            ctype = line.split(":", 1)[1].strip()
    return status, text, ctype


def wait_for_server(timeout=20.0):
    """Poll TCP connectivity until the server accepts, or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=1.0):
                return True
        except OSError:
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
    print("Live WebSocket integration test: telemetry_websocket_server.py")
    print("=" * 72)

    if not os.path.exists(SERVER_PATH):
        print(f"FAIL: server file not found: {SERVER_PATH}")
        return 1

    print(f"[test] launching server process: {SERVER_PATH}")
    proc = subprocess.Popen(
        [sys.executable, SERVER_PATH],
        cwd=BASE_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,  # isolate the server so it can be terminated
    )

    try:
        # ---- wait for the server to come up ----
        start_wait = time.time()
        ready = wait_for_server()
        print(f"[test] server TCP reachable after {time.time() - start_wait:.1f}s -> {'OK' if ready else 'TIMEOUT'}")
        if not ready:
            print("FAIL: server did not become reachable on 127.0.0.1:8910")
            return 1

        # ---- raw socket connection + RFC 6455 upgrade ----
        print("\n[test] raw socket connection + RFC 6455 upgrade")
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        sock = socket.create_connection((HOST, PORT), timeout=5.0)
        sock.sendall(build_upgrade_request(key).encode("latin-1"))

        # Read the HTTP response headers.
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf += chunk
        head, _, buf = buf.partition(b"\r\n\r\n")
        status_line = head.split(b"\r\n", 1)[0].decode("latin-1")
        headers = {}
        for line in head.split(b"\r\n")[1:]:
            if b":" in line:
                k, v = line.split(b":", 1)
                headers[k.strip().lower().decode("latin-1")] = v.strip().decode("latin-1")

        accept = headers.get("sec-websocket-accept", "")
        expected_accept = compute_accept(key)

        print(f"[test] HTTP status line: {status_line}")
        assert "101 Switching Protocols" in status_line, (
            f"expected 101 Switching Protocols, got {status_line!r}"
        )
        assert accept == expected_accept, (
            f"Sec-WebSocket-Accept mismatch: {accept!r} != {expected_accept!r}"
        )
        assert headers.get("upgrade", "").lower() == "websocket", (
            "missing Upgrade: websocket header"
        )
        print(f"[test] HTTP 101 verified; Sec-WebSocket-Accept: {accept}")

        # ---- receive >= 2 consecutive live text frames (JSON telemetry) ----
        frames = []
        deadline = time.time() + 25.0
        while len(frames) < 2 and time.time() < deadline:
            frame = read_frame(sock, buf)
            if frame is None:
                break
            fin, opcode, payload, buf = frame
            if opcode == OPCODE_TEXT:
                try:
                    data = json.loads(payload.decode("utf-8"))
                    frames.append((fin, opcode, data))
                    print(f"[test] received text frame #{len(frames)} "
                          f"timestamp={data.get('timestamp_utc')}")
                except (ValueError, UnicodeDecodeError) as exc:
                    print(f"[test] frame #{len(frames)} is not valid JSON: {exc}")
                    break
            # Other opcodes (ping/pong/close) are ignored by the client.

        print(f"[test] received {len(frames)} valid text frames")
        assert len(frames) >= 2, f"expected >= 2 text frames, got {len(frames)}"
        for fin, opcode, data in frames:
            assert isinstance(data, dict), "telemetry frame must be a JSON object"
            assert data.get("timestamp_utc"), "telemetry frame must contain timestamp_utc"
            assert (
                data.get("gpu_temp_c") is not None
                or data.get("gpu_vram_free_gb") is not None
            ), "telemetry frame must contain GPU/disk telemetry fields"
        print("[test] all live frames are valid JSON telemetry payloads")

        # ---- send opcode 0x8 (Close) frame, gracefully disconnect ----
        print("\n[test] sending opcode 0x8 (Close) frame and gracefully disconnecting")
        close_frame = encode_close_frame()
        sock.sendall(close_frame)
        # Give the server a moment to process the close and clean up.
        time.sleep(0.5)
        sock.close()
        print("[test] client socket closed")

        # ---- terminate the server process cleanly ----
        print("\n[test] terminating server process ...")
        terminate_server(proc)
        print("[test] server terminated cleanly")

        print("\n[test] ALL ASSERTIONS PASSED")
        print("[test] Live WebSocket integration test: PASS")
        return 0
    finally:
        terminate_server(proc)


if __name__ == "__main__":
    sys.exit(main())
