#!/usr/bin/env python3
"""
system_health_audit.py
======================
Standalone telemetry & automation health-audit script for Windows.

Capabilities:
  * Reports free/total disk space (in GB) for every available fixed drive.
  * Reports NVIDIA GPU telemetry (name, driver version, total VRAM,
    free VRAM, GPU temperature) via nvidia-smi.
  * Prints the combined results as pretty-printed JSON.

Only the Python standard library is used, so the script is fully
standalone and runnable with a plain `python` interpreter.
"""

import json
import shutil
import subprocess

# ---------------------------------------------------------------------------
# 1. Disk space for all available fixed drives (C:, D:, F:, ...)
# ---------------------------------------------------------------------------
DISK_DRIVES = ["C:\\", "D:\\", "F:\\"]


def _disk_usage_gb(path):
    """Return free/total disk space for a drive, in GiB (GB)."""
    usage = shutil.disk_usage(path)
    return {
        "drive": path,
        "total_gb": round(usage.total / (1024 ** 3), 2),
        "free_gb": round(usage.free / (1024 ** 3), 2),
    }


def collect_disk_telemetry():
    """Query free/total space (GB) for all available fixed drives."""
    disks = []
    for drive in DISK_DRIVES:
        # Only include drives that actually exist on this system.
        try:
            disks.append(_disk_usage_gb(drive))
        except (FileNotFoundError, OSError):
            continue
    return disks


# ---------------------------------------------------------------------------
# 2. NVIDIA GPU telemetry via nvidia-smi
# ---------------------------------------------------------------------------
GPU_ARGS = [
    "nvidia-smi",
    "--query-gpu=name,driver_version,temperature.gpu,memory.total,memory.free",
    "--format=csv,noheader,nounits",
]


def collect_gpu_telemetry():
    """Query NVIDIA GPU telemetry through nvidia-smi.

    Returns a list of per-GPU dicts (one entry per GPU).
    """
    try:
        result = subprocess.run(
            GPU_ARGS,
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        # nvidia-smi is not available on this system.
        return []

    gpus = []
    for line in result.stdout.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        gpus.append(
            {
                "gpu_name": parts[0],
                "driver_version": parts[1],
                "temperature_c": parts[2],
                # nvidia-smi reports memory in MiB; convert to GiB.
                "total_vram_gb": round(float(parts[3]) / 1024, 2),
                "free_vram_gb": round(float(parts[4]) / 1024, 2),
            }
        )
    return gpus


# ---------------------------------------------------------------------------
# 3. Main entry point
# ---------------------------------------------------------------------------
def main():
    disk_telemetry = collect_disk_telemetry()
    gpu_telemetry = collect_gpu_telemetry()

    telemetry = {
        "system_health_audit": {
            "timestamp_utc": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            ).isoformat(),
            "disks": disk_telemetry,
            "gpus": gpu_telemetry,
        }
    }

    print(json.dumps(telemetry, indent=2))
    return telemetry


if __name__ == "__main__":
    main()
