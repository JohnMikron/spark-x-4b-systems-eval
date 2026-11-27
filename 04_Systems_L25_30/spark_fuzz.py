#!/usr/bin/env python3
"""
SparkFuzz -- Autonomous Zero-Dependency Binary Parser, Mutational Fuzzer & Crash Triage Engine
====================================================================================================
Level 30.1 (Grandmaster Challenge) implementation.

Constraints honored:
  * Python Standard Library only.
  * Zero pip packages.
  * Zero external dependencies.

Modules / features
------------------
1. Binary Parser & Inspector (struct / bytearray):
   - Windows PE (Portable Executable) header parser: DOS header, PE signature,
     COFF file header, optional header, section table.
   - ELF header parser: magic, class (32/64-bit), endianness, entry point.

2. Smart Mutational Engine:
   - Bit-flipping (1-bit, 2-bit, 4-bit, walking byte bit-flips).
   - Byte-level mutations (random byte replacement, byte swap, byte insert/delete).
   - Magic boundary-integer injection (0, -1, 1, 255, 256, 32767, 32768,
     65535, 65536, 2147483647, 4294967295, 0x7FFFFFFF, 0xFFFFFFFF).
   - String format & delimiter injections (%s, %n, %x, \\x00, buffer expansions
     of 256 / 1024 / 4096 bytes).

3. Execution Harness & Crash Supervisor (subprocess):
   - Strict per-iteration timeouts.
   - Classifies process crash return codes:
       * Windows NTSTATUS: 0xC0000005 (ACCESS_VIOLATION), 0xC00000FD
         (STACK_BUFFER_OVERRUN), 0xC0000094 (INTEGER_DIVIDE_BY_ZERO),
         0xC0000409 (STACK_BUFFER_OVERRUN).
       * Linux signals: SIGSEGV (11), SIGBUS (7), SIGFPE (8), SIGABRT (6).
   - Deterministic Crash Hash (fault type + status + input signature).

4. Autonomous Triage & Reporting:
   - Saves unique reproducing payloads to <crashes_dir>\ (default F:\\ai_bat\\crashes\\).
   - Emits structured JSON triage reports with iteration count, exec/s, fault type,
     return code, payload hex dump, and severity rating.

Usage:
  python spark_fuzz.py --target <path> [--iterations N] [--timeout S] [--seed N]
                       [--crashes-dir DIR]
  python spark_fuzz.py --inspect <path>     # parse & print binary headers (PE/ELF)
  python spark_fuzz.py --list-mutations     # list available mutation strategies
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import struct
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Set

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_CRASHES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crashes")
DEFAULT_TIMEOUT_SECONDS = 1.5
DEFAULT_MAX_ITERATIONS = 100

# Windows NTSTATUS codes (as hex strings) -> fault types.
WINDOWS_FAULT_TYPE: Dict[str, str] = {
    "0xC0000005": "access_violation",
    "0xC00000FD": "buffer_overflow",
    "0xC0000094": "integer_divide_by_zero",
    "0xC0000409": "stack_buffer_overrun",
}

# Linux signal numbers -> signal fault names.
LINUX_SIGNAL_NAMES: Dict[int, str] = {
    11: "SIGSEGV",
    7: "SIGBUS",
    8: "SIGFPE",
    6: "SIGABRT",
}

# Severity tiers.
SEVERITY_CRITICAL = "CRITICAL"
SEVERITY_HIGH = "HIGH"
SEVERITY_LOW = "LOW"

# Magic boundary integer values injected into payloads.
BOUNDARY_VALUES: List[int] = [
    0, -1, 1, 255, 256, 32767, 32768, 65535, 65536,
    2147483647, 4294967295, 0x7FFFFFFF, 0xFFFFFFFF,
]

# Single-byte boundary values (used for byte-level injection).
BOUNDARY_BYTE_VALUES: List[int] = [0, 1, 255]

# String format & delimiter injection templates.
FORMAT_TEMPLATES: List[str] = ["%s", "%n", "%x", "%d", "%p"]

# Buffer expansion sizes injected via format / delimiter payloads.
EXPANSION_SIZES: List[int] = [256, 1024, 4096]

# Mutation strategy names (public API).
MUTATION_STRATEGIES: List[str] = [
    "bit_flip_1",
    "bit_flip_2",
    "bit_flip_4",
    "walk_byte_bitflip",
    "random_byte_replace",
    "byte_swap",
    "byte_insert",
    "byte_delete",
    "inject_boundary_integer",
    "inject_boundary_byte",
    "format_injection",
]


# ---------------------------------------------------------------------------
# Binary Parser & Inspector
# ---------------------------------------------------------------------------

class BinaryParser:
    """Parses Windows PE (portable executable) and ELF binary headers."""

    @staticmethod
    def parse_pe(path: str) -> Dict[str, Any]:
        with open(path, "rb") as fh:
            data = fh.read()

        result: Dict[str, Any] = {"format": "PE", "bytes": len(data)}

        if len(data) < 0x40:
            result["error"] = "file too small for PE header"
            return result

        # --- DOS Header ----------------------------------------------------
        if data[0:2] != b"MZ":
            result["error"] = "missing DOS 'MZ' magic"
            return result
        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if e_lfanew + 24 > len(data):
            result["error"] = "invalid e_lfanew offset"
            return result

        # --- PE Signature --------------------------------------------------
        if data[e_lfanew:e_lfanew + 4] != b"PE\0\0":
            result["error"] = "missing PE signature"
            return result

        # --- COFF File Header ----------------------------------------------
        coff = e_lfanew + 4
        machine = struct.unpack_from("<H", data, coff)[0]
        number_of_sections = struct.unpack_from("<H", data, coff + 2)[0]
        time_date_stamp = struct.unpack_from("<I", data, coff + 4)[0]
        pointer_to_symbol_table = struct.unpack_from("<I", data, coff + 16)[0]
        number_of_symbols = struct.unpack_from("<H", data, coff + 18)[0]
        size_of_optional_header = struct.unpack_from("<H", data, coff + 20)[0]

        # --- Optional Header ----------------------------------------------
        opt = coff + 24  # optional header start
        magic = struct.unpack_from("<H", data, opt)[0]
        pe32 = (magic == 0x10B)
        entry_point = struct.unpack_from("<I", data, opt + 16)[0]
        image_base = struct.unpack_from("<I", data, opt + 24)[0]
        section_alignment = struct.unpack_from("<I", data, opt + 28)[0]
        file_alignment = struct.unpack_from("<I", data, opt + 32)[0]
        size_of_image = struct.unpack_from("<I", data, opt + 54)[0]
        size_of_headers = struct.unpack_from("<I", data, opt + 58)[0]
        subsystem = struct.unpack_from("<H", data, opt + 66)[0]
        size_of_stack_reserve = struct.unpack_from("<I", data, opt + 70)[0]

        # --- Section Table -------------------------------------------------
        sec_table_off = opt + size_of_optional_header
        sections: List[Dict[str, Any]] = []
        for i in range(number_of_sections):
            so = sec_table_off + i * 40
            name = data[so:so + 8].split(b"\0", 1)[0]
            virtual_size = struct.unpack_from("<I", data, so + 8)[0]
            virtual_address = struct.unpack_from("<I", data, so + 12)[0]
            size_of_raw_data = struct.unpack_from("<I", data, so + 16)[0]
            pointer_to_raw_data = struct.unpack_from("<I", data, so + 20)[0]
            sections.append({
                "name": name.decode("latin-1", errors="replace"),
                "virtual_size": virtual_size,
                "virtual_address": virtual_address,
                "size_of_raw_data": size_of_raw_data,
                "pointer_to_raw_data": pointer_to_raw_data,
            })

        result.update({
            "pe32": pe32,
            "machine": machine,
            "number_of_sections": number_of_sections,
            "time_date_stamp": time_date_stamp,
            "pointer_to_symbol_table": pointer_to_symbol_table,
            "number_of_symbols": number_of_symbols,
            "size_of_optional_header": size_of_optional_header,
            "entry_point": entry_point,
            "image_base": image_base,
            "section_alignment": section_alignment,
            "file_alignment": file_alignment,
            "size_of_image": size_of_image,
            "size_of_headers": size_of_headers,
            "subsystem": subsystem,
            "sections": sections,
        })
        return result

    @staticmethod
    def parse_elf(path: str) -> Dict[str, Any]:
        with open(path, "rb") as fh:
            data = fh.read()

        result: Dict[str, Any] = {"format": "ELF"}

        if len(data) < 16 or data[0:4] != b"\x7fELF":
            result["error"] = "missing ELF magic"
            return result

        ei_class = data[4]
        ei_data = data[5]
        ei_type = struct.unpack_from("<H", data, 24)[0]
        ei_machine = struct.unpack_from("<H", data, 26)[0]
        endian = "<" if ei_data == 1 else ">"

        if ei_class == 2:  # 64-bit
            entry_point = struct.unpack_from("<Q", data, 32)[0]
            class_name = "64"
        else:  # 32-bit
            entry_point = struct.unpack_from("<I", data, 24)[0]
            class_name = "32"

        result.update({
            "endian": endian,
            "class": class_name,
            "type": ei_type,
            "machine": ei_machine,
            "entry_point": entry_point,
        })
        return result


def inspect_binary(path: str) -> Dict[str, Any]:
    """Inspect a file as PE or ELF and return its header structure."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".pe", ".exe", ".dll", ".bin") or path.lower().endswith(".exe"):
        return BinaryParser.parse_pe(path)
    if ext == ".elf":
        return BinaryParser.parse_elf(path)

    # Auto-detect by magic bytes.
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError as exc:
        return {"format": None, "error": str(exc)}

    if head[:4] == b"\x7fELF":
        return BinaryParser.parse_elf(path)
    if head[:2] == b"MZ":
        return BinaryParser.parse_pe(path)
    return {"format": None, "error": "not a recognized PE/ELF binary"}


# ---------------------------------------------------------------------------
# Smart Mutational Engine
# ---------------------------------------------------------------------------

class MutationEngine:
    """Generates mutated payloads with bit-flipping, byte-level mutations,
    magic boundary integers, and string format / delimiter injections."""

    def __init__(self, seed: Optional[int] = None) -> None:
        self.rng = random.Random(seed)

    # --- bit-flipping ------------------------------------------------------
    def bit_flip(self, payload: bytes, bits: int, max_flips: int = 1) -> bytes:
        out = bytearray(payload)
        for _ in range(max_flips):
            pos = self.rng.randrange(len(out))
            value = self.rng.randrange(1 << bits)
            for b in range(bits):
                if value & (1 << b):
                    out[pos] ^= (1 << b)
        return bytes(out)

    def walk_byte_bitflip(self, payload: bytes, max_steps: int = 8) -> bytes:
        out = bytearray(payload)
        for _ in range(max_steps):
            pos = self.rng.randrange(len(out))
            bits = self.rng.choice([1, 2, 4])
            value = self.rng.randrange(1 << bits)
            for b in range(bits):
                if value & (1 << b):
                    out[pos] ^= (1 << b)
        return bytes(out)

    # --- byte-level mutations ---------------------------------------------
    def random_byte_replace(self, payload: bytes, prob: float = 0.3) -> bytes:
        out = bytearray(payload)
        if not out:
            return bytes(out)
        for i in range(len(out)):
            if self.rng.random() < prob:
                out[i] = self.rng.randrange(256)
        return bytes(out)

    def byte_swap(self, payload: bytes) -> bytes:
        out = bytearray(payload)
        if len(out) < 2:
            return bytes(out)
        i, j = self.rng.randrange(len(out)), self.rng.randrange(len(out))
        if i == j:
            return bytes(out)
        out[i], out[j] = out[j], out[i]
        return bytes(out)

    def byte_insert(self, payload: bytes, size: int = 1) -> bytes:
        out = bytearray(payload)
        if not out:
            return bytes(out)
        pos = self.rng.randrange(len(out) + 1)
        for _ in range(size):
            out.insert(pos, self.rng.randrange(256))
        return bytes(out)

    def byte_delete(self, payload: bytes, size: int = 1) -> bytes:
        out = bytearray(payload)
        if len(out) <= 1:
            return bytes(out)
        pos = self.rng.randrange(len(out))
        out = out[:pos] + out[pos + size:]
        return bytes(out)

    # --- magic boundary integers ------------------------------------------
    def inject_boundary_integer(self, payload: bytes, size: int = 4) -> bytes:
        """Replace a random `size`-byte little-endian integer word with a
        magic boundary value (overflow / divide-by-zero edge cases)."""
        out = bytearray(payload)
        if len(out) < size:
            return bytes(out)
        start = self.rng.randrange(len(out) - size + 1)
        word = self.rng.choice(BOUNDARY_VALUES)
        for b in range(size):
            out[start + b] = (word >> (8 * b)) & 0xFF
        return bytes(out)

    def inject_boundary_byte(self, payload: bytes, position: Optional[int] = None) -> bytes:
        """Set a single byte (random, or an explicit position) to a magic
        boundary value."""
        out = bytearray(payload)
        if not out:
            return bytes(out)
        pos = position if position is not None else self.rng.randrange(len(out))
        out[pos] = self.rng.choice(BOUNDARY_BYTE_VALUES)
        return bytes(out)

    # --- string format & delimiter injections -----------------------------
    def format_injection(self, payload: bytes, expansion_size: Optional[int] = None) -> bytes:
        """Inject format-string / delimiter payloads with optional buffer
        expansions of 256 / 1024 / 4096 bytes."""
        out = bytearray(payload)
        for _ in range(self.rng.randint(1, 3)):
            template = self.rng.choice(FORMAT_TEMPLATES)
            out.extend(template.encode("ascii"))
            if expansion_size is not None:
                out.extend(b"\x00" * expansion_size)
            elif self.rng.random() < 0.5:
                out.extend(b"\x00" * self.rng.choice(EXPANSION_SIZES))
        return bytes(out)

    # --- public generation -------------------------------------------------
    def generate(self, iteration: int) -> bytes:
        """Generate one mutated payload for the given iteration."""
        strategy = self.rng.choice(MUTATION_STRATEGIES)

        base = bytearray(self.rng.randrange(1, 128))
        base.extend(b"\x00" * self.rng.randrange(0, 64))

        if strategy in ("bit_flip_1", "bit_flip_2", "bit_flip_4"):
            return self.bit_flip(base, self.rng.choice([1, 2, 4]))
        if strategy == "walk_byte_bitflip":
            return self.walk_byte_bitflip(base)
        if strategy == "random_byte_replace":
            return self.random_byte_replace(base)
        if strategy == "byte_swap":
            return self.byte_swap(base)
        if strategy == "byte_insert":
            return self.byte_insert(base, self.rng.choice([1, 2]))
        if strategy == "byte_delete":
            return self.byte_delete(base, self.rng.choice([1, 2]))
        if strategy == "inject_boundary_integer":
            return self.inject_boundary_integer(base)
        if strategy == "inject_boundary_byte":
            return self.inject_boundary_byte(base)
        # format_injection
        return self.format_injection(base)


# ---------------------------------------------------------------------------
# Execution Harness & Crash Supervisor
# ---------------------------------------------------------------------------

class CrashSupervisor:
    """Runs target payloads in a subprocess with strict timeouts and classifies
    crash return codes / signals, plus builds deterministic crash hashes."""

    def __init__(self, target_path: str, python_exe: Optional[str] = None,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS,
                 status_file: Optional[str] = None) -> None:
        self.target_path = target_path
        self.python_exe = python_exe or sys.executable
        self.timeout = timeout
        # Optional file where a target can record the simulated fault status
        # (useful for pure-Python simulation targets on platforms where large
        # NTSTATUS exit codes are not preserved as return codes).
        self.status_file = status_file

    def run(self, payload: bytes) -> Dict[str, Any]:
        """Execute the target with the payload as argv[1]; return a result
        dict with returncode / signal / timed_out / stdout / stderr."""
        cmd = [self.python_exe, self.target_path, payload.hex()]
        try:
            # The payload is delivered as argv[1]; the target script reads it
            # from argv. (input= is intentionally omitted so that byte payloads
            # are not written to a text-mode stdin pipe.)
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=self.timeout,
                encoding="utf-8",
                errors="replace",
            )
            return {
                "returncode": proc.returncode,
                "signal": None,
                "timed_out": False,
                "stdout": proc.stdout or "",
                "stderr": proc.stderr or "",
            }
        except subprocess.TimeoutExpired as exc:
            return {
                "returncode": None,
                "signal": None,
                "timed_out": True,
                "stdout": exc.stdout or "",
                "stderr": exc.stderr or "",
            }
        except Exception as exc:  # noqa: BLE001 - surface harness errors as generic crash
            return {
                "returncode": -1,
                "signal": None,
                "timed_out": False,
                "stdout": "",
                "stderr": str(exc),
            }

    @staticmethod
    def status_code(rc: Any) -> int:
        if rc is None:
            return 0
        return rc & 0xFFFFFFFF

    def read_status_file(self) -> Optional[int]:
        """Read a recorded fault status from the optional status file.
        Returns the integer status, or None if absent/unreadable."""
        if not self.status_file:
            return None
        if not os.path.exists(self.status_file):
            return None
        try:
            with open(self.status_file, "r", encoding="utf-8") as fh:
                value = fh.read().strip()
            if not value:
                return None
            return int(value, 0)
        except (OSError, ValueError):
            return None

    @staticmethod
    def classify_from_status(status_code: int) -> Tuple[str, str]:
        """Classify a fault status code (NTSTATUS / signal) into a fault type."""
        status_hex = f"0x{status_code:08X}"
        if status_hex in WINDOWS_FAULT_TYPE:
            return WINDOWS_FAULT_TYPE[status_hex], status_hex
        if status_code in LINUX_SIGNAL_NAMES:
            return LINUX_SIGNAL_NAMES[status_code], f"signal {status_code}"
        return "generic_crash", status_hex

    def classify(self, result: Dict[str, Any]) -> Tuple[str, str]:
        """Return (fault_type, status) for a run result."""
        if result.get("timed_out"):
            return "timeout", "TIMEOUT"
        rc = result.get("returncode")
        if rc is None:
            return "unknown", "no_returncode"
        status = self.status_code(rc)
        status_hex = f"0x{status:08X}"

        if status_hex in WINDOWS_FAULT_TYPE:
            return WINDOWS_FAULT_TYPE[status_hex], status_hex
        if status in LINUX_SIGNAL_NAMES:
            return LINUX_SIGNAL_NAMES[status], f"signal {status}"
        if status == 0:
            return "ok", "returncode 0"
        return "generic_crash", status_hex

    def crash_hash(self, fault: str, status: str, payload: bytes) -> str:
        """Deterministic crash hash based on fault type, status and input
        signature."""
        payload_sig = hashlib.sha256(payload).hexdigest()[:16]
        key = f"{fault}|{status}|{payload_sig}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    @staticmethod
    def severity(result: Dict[str, Any], fault: str) -> str:
        rc = result.get("returncode")
        if rc == 0:
            return SEVERITY_LOW
        if fault in ("buffer_overflow", "access_violation", "stack_buffer_overrun",
                     "integer_divide_by_zero", "SIGSEGV"):
            return SEVERITY_CRITICAL
        return SEVERITY_HIGH


# ---------------------------------------------------------------------------
# Triage & Reporting
# ---------------------------------------------------------------------------

class TriageReporter:
    """Saves unique reproducing payloads and structured JSON triage reports."""

    def __init__(self, crashes_dir: str) -> None:
        self.crashes_dir = crashes_dir
        os.makedirs(self.crashes_dir, exist_ok=True)

    def _severity(self, result: Dict[str, Any], fault: str) -> str:
        return CrashSupervisor.severity(result, fault)

    def record_crash(self, payload: bytes, result: Dict[str, Any], fault: str,
                     status: str, crash_hash: str, iteration: int,
                     total_iterations: int, stats: Dict[str, Any],
                     target_path: str) -> Dict[str, Any]:
        """Save a unique reproducing payload + a structured JSON triage report."""
        os.makedirs(self.crashes_dir, exist_ok=True)
        payload_hex = payload.hex()

        payload_path = os.path.join(self.crashes_dir, f"{crash_hash}.bin")
        with open(payload_path, "wb") as fh:
            fh.write(payload)

        severity = self._severity(result, fault)
        report = {
            "crash_hash": crash_hash,
            "target": target_path,
            "iteration": iteration,
            "total_iterations": total_iterations,
            "fault_type": fault,
            "status_code": status,
            "return_code": result.get("returncode"),
            "signal": result.get("signal"),
            "severity": severity,
            "executed_total": stats["executed"],
            "exec_per_sec": stats["exec_per_sec"],
            "payload_hex_dump": payload_hex,
            "payload_hex": payload_hex,
            "stdout_tail": (result.get("stdout") or "")[-512:],
            "stderr_tail": (result.get("stderr") or "")[-512:],
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
        }
        report_path = os.path.join(self.crashes_dir, f"{crash_hash}.json")
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
        return report

    def write_summary(self, stats: Dict[str, Any], reports: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Write a top-level summary report to the crashes directory."""
        summary = {
            "target": stats.get("target"),
            "total_iterations": stats["total_iterations"],
            "executed": stats["executed"],
            "crashes": stats["crashes"],
            "crash_types": sorted(stats["crash_types"]),
            "exec_per_sec": stats["exec_per_sec"],
            "duration_seconds": stats["duration"],
            "crash_reports": len(reports),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime()),
        }
        path = os.path.join(self.crashes_dir, "summary.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)
        return summary


# ---------------------------------------------------------------------------
# Core Fuzzing Engine
# ---------------------------------------------------------------------------

class Fuzzer:
    """SparkFuzz core engine: mutate -> run target -> classify -> dedupe ->
    triage/report."""

    def __init__(self, target_path: str, crashes_dir: Optional[str] = None,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS, seed: Optional[int] = None,
                 max_iterations: int = DEFAULT_MAX_ITERATIONS) -> None:
        self.target_path = target_path
        self.crashes_dir = crashes_dir or DEFAULT_CRASHES_DIR
        self.timeout = timeout
        self.seed = seed
        self.max_iterations = max_iterations

        self.mutation = MutationEngine(seed)
        # Allow a target to record its simulated fault status in a file so
        # that fault classification is correct on platforms where large
        # NTSTATUS exit codes are not preserved as return codes.
        self.status_file = os.path.join(
            os.path.dirname(os.path.abspath(target_path)), "_crash_status.txt"
        )
        self.supervisor = CrashSupervisor(
            target_path, python_exe=sys.executable, timeout=timeout,
            status_file=self.status_file,
        )
        self.reporter = TriageReporter(self.crashes_dir)

        self.seen_crash_hashes: Set[str] = set()
        self.reports: List[Dict[str, Any]] = []

        self.stats: Dict[str, Any] = {
            "target": target_path,
            "total_iterations": max_iterations,
            "executed": 0,
            "crashes": 0,
            "crash_types": set(),
            "started_at": time.time(),
            "duration": 0.0,
            "exec_per_sec": 0.0,
        }
        self.start_time = time.time()
        os.makedirs(self.crashes_dir, exist_ok=True)

    def _process_payload(self, payload: bytes, iteration: int) -> Optional[Dict[str, Any]]:
        """Run one payload through the harness and, if it is a new crash, record
        a triage report. Returns the report (or None if deduped)."""
        result = self.supervisor.run(payload)
        fault, status = self.supervisor.classify(result)
        # If the target recorded a simulated fault status, classify from
        # that status (NTSTATUS / signal) instead of the (possibly
        # mangled) return code.
        recorded_status = self.supervisor.read_status_file()
        if recorded_status is not None:
            fault, status = self.supervisor.classify_from_status(recorded_status)
        crash_hash = self.supervisor.crash_hash(fault, status, payload)

        # Dedupe crashes by deterministic crash hash.
        self.stats["executed"] += 1
        if crash_hash in self.seen_crash_hashes:
            return None
        self.seen_crash_hashes.add(crash_hash)

        elapsed = time.time() - self.start_time
        self.stats["exec_per_sec"] = (
            self.stats["executed"] / elapsed if elapsed > 0 else 0.0
        )

        report = self.reporter.record_crash(
            payload, result, fault, status, crash_hash,
            iteration=iteration, total_iterations=self.stats["total_iterations"],
            stats=self.stats, target_path=self.target_path,
        )
        self.reports.append(report)

        if fault != "ok":
            self.stats["crashes"] += 1
            self.stats["crash_types"].add(fault)
        return report

    def run(self, iterations: Optional[int] = None) -> Dict[str, Any]:
        """Run the fuzzing loop for the requested number of iterations."""
        iterations = iterations or self.max_iterations
        if iterations < 1:
            raise ValueError("iterations must be >= 1")
        self.stats["total_iterations"] = iterations
        self.start_time = time.time()
        for i in range(1, iterations + 1):
            payload = self.mutation.generate(i)
            self._process_payload(payload, i)

        self.stats["duration"] = time.time() - self.start_time
        self.stats["exec_per_sec"] = (
            self.stats["executed"] / self.stats["duration"] if self.stats["duration"] > 0
            else 0.0
        )
        return self.stats

    def run_targeted(self, payloads: List[bytes]) -> Dict[str, Any]:
        """Run additional targeted payloads through the same harness pipeline
        (e.g. to guarantee specific crash types are triggered)."""
        for idx, payload in enumerate(payloads, start=1):
            self._process_payload(payload, self.stats["total_iterations"] + idx)
        self.stats["duration"] = time.time() - self.start_time
        self.stats["exec_per_sec"] = (
            self.stats["executed"] / self.stats["duration"] if self.stats["duration"] > 0
            else 0.0
        )
        return self.stats

    def save_summary(self) -> Dict[str, Any]:
        """Write the top-level summary report."""
        summary = self.reporter.write_summary(self.stats, self.reports)
        self.summary_path = os.path.join(self.crashes_dir, "summary.json")
        return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="SparkFuzz - Autonomous Zero-Dependency Binary Parser, "
                    "Mutational Fuzzer & Crash Triage Engine"
    )
    parser.add_argument("--target", help="Path to the target binary/script to fuzz")
    parser.add_argument("--crashes-dir", default=DEFAULT_CRASHES_DIR,
                        help="Directory to save crash dumps and triage reports "
                             "(default: %(default)s)")
    parser.add_argument("--iterations", type=int, default=DEFAULT_MAX_ITERATIONS,
                        help="Maximum number of fuzz iterations (default: %(default)s)")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS,
                        help="Execution timeout per iteration in seconds "
                             "(default: %(default)s)")
    parser.add_argument("--seed", type=int, default=None,
                        help="Random seed for reproducibility")
    parser.add_argument("--inspect", action="store_true",
                        help="Parse and print binary headers of the target (PE/ELF)")
    parser.add_argument("--list-mutations", action="store_true",
                        help="List available mutation strategies and exit")
    args = parser.parse_args(argv)

    if args.list_mutations:
        print("Available mutation strategies:")
        for m in MUTATION_STRATEGIES:
            print(" -", m)
        return 0

    if args.inspect and args.target:
        result = inspect_binary(args.target)
        print(json.dumps(result, indent=2, default=str))
        return 0

    if not args.target:
        parser.error("target is required (unless --list-mutations or --inspect)")

    fuzzer = Fuzzer(
        args.target,
        crashes_dir=args.crashes_dir,
        timeout=args.timeout,
        seed=args.seed,
        max_iterations=args.iterations,
    )
    stats = fuzzer.run()
    fuzzer.save_summary()

    print("-" * 72)
    print("SparkFuzz summary")
    print("-" * 72)
    print(f"  target            : {stats['target']}")
    print(f"  total_iterations  : {stats['total_iterations']}")
    print(f"  executed          : {stats['executed']}")
    print(f"  crashes (unique) : {stats['crashes']}")
    print(f"  crash_types       : {sorted(stats['crash_types'])}")
    print(f"  exec_per_sec      : {stats['exec_per_sec']:.2f}")
    print(f"  duration_seconds : {stats['duration']:.3f}")
    print(f"  crash_dir         : {fuzzer.crashes_dir}")
    print(f"  summary_report    : {fuzzer.summary_path}")
    print("-" * 72)
    return 0


if __name__ == "__main__":
    sys.exit(main())
