#!/usr/bin/env python3
"""Guarded, bounded synthetic intensity-change trial for an isolated Linux container.

Preview is the default. Execution requires a finite cgroup-v2 memory limit,
an explicit approval name, and a typed confirmation. The worker is intentionally
small and self-contained; it does not import or run the unbounded project load
generator.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


INTENSITY_MIB = {"low": 16, "medium": 32}
MAX_DURATION_SECONDS = 60
MAX_CONTAINER_MIB = 2048
RESERVE_MIB = 256
CONFIRMATION = "RUN MEMBER3 ISOLATED TRIAL"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_cgroup_memory() -> tuple[int, int]:
    """Return current and limit bytes for cgroup v2; reject unlimited/unknown."""
    root = Path("/sys/fs/cgroup")
    try:
        limit_text = (root / "memory.max").read_text().strip()
        current_text = (root / "memory.current").read_text().strip()
        if limit_text == "max":
            raise ValueError("container has no finite cgroup memory limit")
        limit, current = int(limit_text), int(current_text)
    except (OSError, ValueError) as exc:
        raise RuntimeError("cannot verify a finite cgroup-v2 memory limit") from exc
    if limit <= 0 or current < 0:
        raise RuntimeError("cgroup memory readings are invalid")
    if limit > MAX_CONTAINER_MIB * 1024 * 1024:
        raise RuntimeError(f"container limit exceeds {MAX_CONTAINER_MIB} MiB trial cap")
    if limit < (RESERVE_MIB + INTENSITY_MIB["medium"] + 64) * 1024 * 1024:
        raise RuntimeError("container needs at least 352 MiB for the trial and safety reserve")
    return current, limit


def run_worker(intensity: str, duration: int) -> int:
    """Bounded child workload; allocation is fixed and never host-relative."""
    size = INTENSITY_MIB[intensity] * 1024 * 1024
    block = bytearray(size)
    for offset in range(0, size, 4096):
        block[offset] = 1
    end = time.monotonic() + duration
    while time.monotonic() < end:
        # Touch a small rotating set of pages to keep the allocation resident.
        for offset in range(0, min(size, 1024 * 1024), 4096):
            block[offset] = (block[offset] + 1) % 256
        time.sleep(0.1)
    del block
    return 0


def run_stage(intensity: str, duration: int, limit_bytes: int) -> dict[str, Any]:
    started = utc_now()
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--worker", intensity, str(duration)],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    samples = []
    stop_reason = "duration_complete"
    deadline = time.monotonic() + duration + 5
    try:
        while proc.poll() is None:
            current, _ = read_cgroup_memory()
            remaining = limit_bytes - current
            samples.append({"time": utc_now(), "cgroup_current_bytes": current,
                            "remaining_to_limit_bytes": remaining})
            if remaining < RESERVE_MIB * 1024 * 1024:
                stop_reason = "safety_reserve_breached"
                proc.terminate()
                break
            if time.monotonic() > deadline:
                stop_reason = "stage_timeout"
                proc.kill()
                break
            time.sleep(1)
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
            stop_reason = "child_exit_unconfirmed_until_killed"
    finally:
        stderr = proc.stderr.read() if proc.stderr else ""
        if proc.poll() is None:
            proc.kill()
            proc.wait()
            stop_reason = "child_exit_unconfirmed_until_killed"
    return {
        "intensity": intensity,
        "configured_workload_mib": INTENSITY_MIB[intensity],
        "started_at": started,
        "stopped_at": utc_now(),
        "exit_code": proc.returncode,
        "stop_reason": stop_reason,
        "stderr": stderr[-1000:],
        "samples": samples,
    }


def save_record(record: dict[str, Any], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(destination.suffix + ".tmp")
    tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    tmp.replace(destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--starting-intensity", choices=INTENSITY_MIB, default="medium")
    parser.add_argument("--target-intensity", choices=INTENSITY_MIB, default="low")
    parser.add_argument("--duration-seconds", type=int, default=10)
    parser.add_argument("--approved-by", help="Human approver identifier; required with --execute")
    parser.add_argument("--execute", action="store_true", help="Run only after container and approval checks")
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parent / "trial_records" / "latest_trial.json")
    parser.add_argument("--worker", nargs=2, metavar=("INTENSITY", "SECONDS"), help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker:
        intensity, seconds = args.worker
        if intensity not in INTENSITY_MIB:
            return 2
        return run_worker(intensity, int(seconds))

    if not 1 <= args.duration_seconds <= MAX_DURATION_SECONDS:
        parser.error(f"--duration-seconds must be between 1 and {MAX_DURATION_SECONDS}")
    if args.starting_intensity == args.target_intensity:
        parser.error("starting and target intensities must differ")

    plan = {
        "schema_version": "1.0",
        "trial_id": str(uuid.uuid4()),
        "created_at": utc_now(),
        "environment": "linux_cgroup_v2_required",
        "starting_intensity": args.starting_intensity,
        "target_intensity": args.target_intensity,
        "rollback_intensity": args.starting_intensity,
        "duration_seconds_per_stage": args.duration_seconds,
        "bounded_workload_mib": INTENSITY_MIB,
        "container_memory_cap_mib": MAX_CONTAINER_MIB,
        "minimum_container_headroom_mib": RESERVE_MIB,
        "execution": "not_performed",
    }
    if not args.execute:
        print(json.dumps({"mode": "preview", "plan": plan}, indent=2))
        return 0

    if platform.system() != "Linux":
        parser.error("execution is restricted to an isolated Linux container")
    if not args.approved_by or not args.approved_by.strip():
        parser.error("--approved-by is required for execution")
    try:
        current, limit = read_cgroup_memory()
    except RuntimeError as exc:
        parser.error(str(exc))
    if limit - current < RESERVE_MIB * 1024 * 1024:
        parser.error("container has less than the required 256 MiB memory headroom; no workload was started")

    print(f"Container memory limit: {limit // (1024 * 1024)} MiB; current use: {current // (1024 * 1024)} MiB")
    print(f"This runs bounded {args.starting_intensity} → {args.target_intensity} → {args.starting_intensity} stages.")
    if input(f'Type "{CONFIRMATION}" to continue: ').strip() != CONFIRMATION:
        parser.error("confirmation did not match; no workload was started")

    record = {
        **plan,
        "environment": {"kind": "linux_cgroup_v2", "memory_limit_bytes": limit,
                        "initial_memory_current_bytes": current},
        "approval": {"required": True, "approved_by": args.approved_by.strip(), "approved_at": utc_now()},
        "execution": "started",
        "stages": [],
        "classification": "inconclusive",
        "restored_original_intensity": False,
    }
    try:
        for intensity in (args.starting_intensity, args.target_intensity):
            stage = run_stage(intensity, args.duration_seconds, limit)
            record["stages"].append(stage)
            if stage["stop_reason"] != "duration_complete" or stage["exit_code"] != 0:
                record["execution"] = "aborted"
                record["abort_reason"] = stage["stop_reason"]
                break
        else:
            # Restore the recorded starting condition briefly, then stop cleanly.
            restore = run_stage(args.starting_intensity, min(5, args.duration_seconds), limit)
            record["stages"].append(restore)
            record["restored_original_intensity"] = (
                restore["stop_reason"] == "duration_complete" and restore["exit_code"] == 0
            )
            record["execution"] = "completed" if record["restored_original_intensity"] else "aborted"
            record["classification"] = "resource_usage_trial_only" if record["restored_original_intensity"] else "inconclusive"
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        record["execution"] = "aborted"
        record["abort_reason"] = f"controller_error: {exc}"
    finally:
        record["finished_at"] = utc_now()
        save_record(record, args.output)
    print(json.dumps({"record_path": str(args.output), "execution": record["execution"],
                      "classification": record["classification"],
                      "restored_original_intensity": record["restored_original_intensity"]}, indent=2))
    return 0 if record["execution"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
