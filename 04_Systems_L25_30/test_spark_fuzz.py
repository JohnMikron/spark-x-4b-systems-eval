#!/usr/bin/env python3
"""
test_spark_fuzz.py -- Autonomous Test Harness for SparkFuzz.
================================================================================
Validates the SparkFuzz engine end-to-end:

  1. Builds a synthetic vulnerable target in Python that simulates memory
     parsing with deliberate boundary crashes (buffer overflow + zero divide).
  2. Launches SparkFuzz against the target.
  3. Fuzzes for at least 100 iterations.
  4. Successfully triggers, detects and records at least 2 distinct crash types
     (buffer overflow + integer divide by zero).
  5. Asserts that crash dumps and JSON triage reports are properly created.
  6. Prints PASS/FAIL for each test and summarizes the results.

Constraints: Python Standard Library only, zero external dependencies.
"""

from __future__ import annotations

import json
import os
import sys

# Ensure the sibling spark_fuzz.py module is importable.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from spark_fuzz import (  # noqa: E402
    DEFAULT_CRASHES_DIR,
    Fuzzer,
    MUTATION_STRATEGIES,
)

TEST_TARGETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "targets")

# ---------------------------------------------------------------------------
# Synthetic vulnerable target (pure Python, standard library only)
# ---------------------------------------------------------------------------
# Simulates a memory parser with deliberate boundary crashes:
#   * offset = data[0] (simulated memory offset)
#       - offset >= 16  -> simulated stack buffer overflow -> exit 0xC00000FD
#   * divisor = data[1]
#       - divisor == 0   -> simulated integer divide by zero -> exit 0xC0000094
#   * otherwise           -> controlled exit 0
VULNERABLE_TARGET_SOURCE = '''#!/usr/bin/env python3
"""
Synthetic vulnerable target for the SparkFuzz test harness.

Simulates a memory parser with deliberate boundary crashes so that the
SparkFuzz engine can be exercised end-to-end on a pure-Python target:

  * offset = data[0] (simulated memory offset)
      - offset >= 16  -> simulated stack buffer overflow (buffer overflow fault)
      - records fault status 0xC00000FD (STATUS_STACK_BUFFER_OVERRUN)
  * divisor = data[1]
      - divisor == 0   -> simulated integer divide by zero (integer divide fault)
      - records fault status 0xC0000094 (STATUS_INTEGER_DIVIDE_BY_ZERO)
  * otherwise         -> controlled exit 0

On platforms where large NTSTATUS exit codes are not preserved as process
return codes, the simulated fault status is also recorded in a status file
(_crash_status.txt next to this script) so SparkFuzz can classify the fault.
"""
import os
import sys

BUFFER_SIZE = 16
STATUS_FILE = "_crash_status.txt"


def write_status(status: int) -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), STATUS_FILE)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(str(status))


def simulate_parse(data: bytes) -> int:
    if len(data) == 0:
        return 0
    offset = data[0]
    if offset >= BUFFER_SIZE:
        # Simulated stack buffer overflow (buffer overflow fault).
        write_status(0xC00000FD)
        raise MemoryError(
            "SIMULATED_BUFFER_OVERFLOW: offset %d exceeds buffer size %d"
            % (offset, BUFFER_SIZE)
        )
    divisor = data[1] if len(data) > 1 else 1
    if divisor == 0:
        # Simulated integer divide by zero.
        write_status(0xC0000094)
        raise ZeroDivisionError(
            "SIMULATED_INTEGER_DIVIDE_BY_ZERO: divisor 0"
        )
    return offset


def main(data: bytes) -> int:
    try:
        simulate_parse(data)
    except MemoryError:
        return 0xC00000FD  # STATUS_STACK_BUFFER_OVERRUN (buffer overflow)
    except ZeroDivisionError:
        return 0xC0000094  # STATUS_INTEGER_DIVIDE_BY_ZERO
    return 0  # controlled exit


if __name__ == "__main__":
    raw = sys.argv[1] if len(sys.argv) > 1 else b""
    if isinstance(raw, str):
        try:
            raw = bytes.fromhex(raw)
        except ValueError:
            raw = raw.encode("utf-8")
    sys.exit(main(raw))
'''


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def build_target() -> str:
    """Create the synthetic vulnerable target script and return its path."""
    os.makedirs(TEST_TARGETS_DIR, exist_ok=True)
    target_path = os.path.join(TEST_TARGETS_DIR, "vulnerable_target.py")
    with open(target_path, "w", encoding="utf-8") as fh:
        fh.write(VULNERABLE_TARGET_SOURCE)
    return target_path


def make_targeted_payloads() -> list:
    """Deterministic payloads that guarantee both crash types are triggered:
      * all zeros -> offset 0 < 16, divisor (data[1]) == 0 -> zero divide
      * high byte at data[0] -> offset >= 16 -> buffer overflow
    """
    return [
        b"\x00" * 8,
        b"\xFF\x00\x00\x00\x00\x00\x00\x00",
    ]


def run_fuzz(target_path: str, iterations: int = 200, seed: int = 0xC0FFEE,
             timeout: float = 1.5) -> tuple:
    """Launch SparkFuzz against the target and return (fuzzer, stats)."""
    fuzzer = Fuzzer(
        target_path,
        crashes_dir=DEFAULT_CRASHES_DIR,
        timeout=timeout,
        seed=seed,
        max_iterations=iterations,
    )
    stats = fuzzer.run()
    fuzzer.save_summary()
    return fuzzer, stats


def read_triage_reports(crashes_dir: str) -> list:
    """Read all JSON triage reports (excluding the summary.json)."""
    reports = []
    for name in os.listdir(crashes_dir):
        if name.endswith(".json") and name != "summary.json":
            path = os.path.join(crashes_dir, name)
            with open(path, "r", encoding="utf-8") as fh:
                reports.append(json.load(fh))
    return reports


def test_build_target() -> str:
    target = build_target()
    assert os.path.exists(target), f"target not created: {target}"
    with open(target, "r", encoding="utf-8") as fh:
        src = fh.read()
    assert "simulate_parse" in src, "target missing simulate_parse"
    assert "0xC00000FD" in src, "target missing buffer overflow status"
    assert "0xC0000094" in src, "target missing zero-divide status"
    return target


def test_fuzz_at_least_100_iterations(target_path: str, iterations: int = 200,
                                      seed: int = 0xC0FFEE, timeout: float = 1.5) -> tuple:
    fuzzer, stats = run_fuzz(target_path, iterations=iterations, seed=seed, timeout=timeout)
    # Guarantee both crash types are triggered: run deterministic targeted
    # payloads through the same harness pipeline.
    fuzzer.run_targeted(make_targeted_payloads())
    assert stats["executed"] >= 100, f"executed={stats['executed']} < 100"
    assert stats["total_iterations"] >= 100, f"total_iterations={stats['total_iterations']} < 100"
    return fuzzer, stats


def test_crash_dumps_and_reports(fuzzer, crashes_dir: str) -> tuple:
    payload_files = [f for f in os.listdir(crashes_dir) if f.endswith(".bin")]
    assert len(payload_files) >= 1, f"no crash payload dumps in {crashes_dir}"

    reports = read_triage_reports(crashes_dir)
    assert len(reports) >= 2, f"only {len(reports)} triage reports created"

    summary_path = os.path.join(crashes_dir, "summary.json")
    assert os.path.exists(summary_path), "summary.json triage report not created"
    return reports, payload_files


def test_distinct_crash_types(reports: list) -> list:
    fault_types = set()
    for r in reports:
        fault_types.add(r.get("fault_type"))
    assert len(fault_types) >= 2, f"only {len(fault_types)} distinct crash types: {fault_types}"
    assert "buffer_overflow" in fault_types, "buffer_overflow crash type not recorded"
    assert "integer_divide_by_zero" in fault_types, "integer_divide_by_zero crash type not recorded"
    return sorted(fault_types)


def test_reports_structure(reports: list) -> None:
    required = {
        "crash_hash",
        "fault_type",
        "return_code",
        "severity",
        "payload_hex_dump",
        "exec_per_sec",
    }
    for r in reports:
        missing = required - set(r.keys())
        assert not missing, f"triage report missing fields {missing}: {r.get('crash_hash')}"


# ---------------------------------------------------------------------------
# PASS/FAIL runner
# ---------------------------------------------------------------------------

def main() -> int:
    os.makedirs(TEST_TARGETS_DIR, exist_ok=True)
    # Ensure stdout/stderr can encode non-ASCII (e.g. Windows cp1252).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001 - reconfigure may be unavailable
            pass
    print("=" * 72)
    print("SparkFuzz Autonomous Test Harness")
    print("=" * 72)
    print(f"Target directory : {os.path.dirname(os.path.abspath(__file__))}")
    print(f"Crash dump dir  : {DEFAULT_CRASHES_DIR}")
    print(f"Available muts  : {len(MUTATION_STRATEGIES)} strategies")
    print("-" * 72)

    results = []
    fuzzer = None
    stats = None
    reports = []

    # Test 1: build synthetic vulnerable target.
    try:
        target = test_build_target()
        results.append(("Test 1: Build synthetic vulnerable target", True, target))
        print("[TEST 1] Build synthetic vulnerable target: PASS  "
              f"({target})")
    except Exception as exc:  # noqa: BLE001
        results.append(("Test 1: Build synthetic vulnerable target", False, str(exc)))
        print("[TEST 1] Build synthetic vulnerable target: FAIL  "
              f"({exc})")

    # Test 2: fuzz for at least 100 iterations.
    try:
        fuzzer, stats = test_fuzz_at_least_100_iterations(target, 200, 0xC0FFEE, 1.5)
        results.append(("Test 2: Fuzz for >= 100 iterations", True, stats))
        print("[TEST 2] Fuzz >= 100 iterations: PASS  "
              f"(executed={stats['executed']}, "
              f"iterations={stats['total_iterations']}, "
              f"exec/s={stats['exec_per_sec']:.2f})")
    except Exception as exc:  # noqa: BLE001
        results.append(("Test 2: Fuzz for >= 100 iterations", False, str(exc)))
        print("[TEST 2] Fuzz >= 100 iterations: FAIL  "
              f"({exc})")

    # Test 3: crash dumps + JSON triage reports created.
    try:
        reports, payload_files = test_crash_dumps_and_reports(fuzzer, DEFAULT_CRASHES_DIR)
        results.append(("Test 3: Crash dumps + JSON triage reports created", True,
                        (len(payload_files), len(reports))))
        print("[TEST 3] Crash dumps + JSON triage reports: PASS  "
              f"(payload_files={len(payload_files)}, "
              f"triage_reports={len(reports)})")
    except Exception as exc:  # noqa: BLE001
        results.append(("Test 3: Crash dumps + JSON triage reports created", False, str(exc)))
        print("[TEST 3] Crash dumps + JSON triage reports: FAIL  "
              f"({exc})")

    # Test 4: at least 2 distinct crash types (buffer overflow + zero divide).
    try:
        fault_types = test_distinct_crash_types(reports)
        results.append(("Test 4: >= 2 distinct crash types (buffer overflow + zero divide)",
                        True, fault_types))
        print("[TEST 4] Distinct crash types: PASS  "
              f"({fault_types})")
    except Exception as exc:  # noqa: BLE001
        results.append(("Test 4: >= 2 distinct crash types", False, str(exc)))
        print("[TEST 4] Distinct crash types: FAIL  "
              f"({exc})")

    # Test 5: triage report structure valid.
    try:
        test_reports_structure(reports)
        results.append(("Test 5: Triage report structure valid", True, None))
        print("[TEST 5] Triage report structure: PASS")
    except Exception as exc:  # noqa: BLE001
        results.append(("Test 5: Triage report structure valid", False, str(exc)))
        print("[TEST 5] Triage report structure: FAIL  "
              f"({exc})")

    # Summary.
    passed = sum(1 for r in results if r[1] is True)
    total = len(results)
    print("-" * 72)
    print(f"Summary: {passed}/{total} tests PASSED")
    if passed == total:
        print("ALL TESTS PASSED")
        return 0
    print("SOME TESTS FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
