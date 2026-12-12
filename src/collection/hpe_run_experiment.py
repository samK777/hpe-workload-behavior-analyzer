# -*- coding: utf-8 -*-
"""
Production-grade orchestrator for HPE workload telemetry collection.

Design decisions:
  - Exactly one workload's generator + collector pair runs at a time on a
    given machine. hpe_collector.py records SYSTEM-WIDE metrics, so running
    multiple load generators simultaneously on one machine would contaminate
    every one of those labeled CSVs with load from the other generators.
    Mac and Windows are separate physical machines, so they still run in
    parallel with each other - just not with themselves.
  - Each workload type is run several independent times ("repeats") instead
    of once for a long duration, so rows aren't all autocorrelated samples
    from a single session.
  - Each repeat gets a randomized intensity (low/medium/high), cycled so all
    three levels get covered across the repeats for a given type.
  - The full run order is shuffled across types, so thermal drift / time-of-
    day effects don't correlate with the label.
  - A cooldown pause between runs lets the system settle back down so one
    run's load doesn't bleed into the next run's first samples.
  - Every run's exact parameters are logged to a manifest CSV, and all
    per-run system CSVs are merged into one final model-ready CSV at the end.

FAIL-FAST DATA-INTEGRITY GUARANTEES:
  - Every run is validated before it is accepted: the collector must exit
    with code 0, the load-generator process must not have died early, and
    the resulting system CSV must contain at least 80% of the expected
    number of samples.
  - The instant any run fails validation, the experiment stops immediately
    with a clear "FATAL" message naming which run and why - it does NOT
    continue on to the next workload with a hole in the data, and it does
    NOT attempt the final merge (so a half-broken merged CSV can never be
    produced).
  - Any leftover generator/collector processes are killed on the way out,
    on both a validation failure and an operator interrupt (Ctrl+C).
  - The manifest CSV is flushed after every successful run, so if a later
    run does fail, everything collected before the failure is still on
    disk and traceable.
  - The process exits with code 0 only on a fully successful, fully merged
    run, and code 1 on any failure/interruption - so a calling script (or a
    human reading the exit code) can never mistake a failed run for success.

Usage:
    python hpe_run_experiment.py
    python hpe_run_experiment.py --runs-per-type 4 --duration 100 --seed 42
"""

import os
import csv
import sys
import json
import time
import random
import signal
import platform
import argparse
import subprocess
import multiprocessing
from datetime import datetime

import hpe_workload_generators as wg


HERE = os.path.dirname(os.path.abspath(__file__))
COLLECTOR = os.path.join(HERE, "hpe_collector.py")

GENERATORS = {
    "normal": wg.normal,
    "cpu_intensive": wg.cpu_intensive,
    "memory_intensive": wg.memory_intensive,
    "disk_intensive": wg.disk_intensive,
    "network_intensive": wg.network_intensive,
    "bursty": wg.bursty,
    "stress": wg.stress,
    "gpu_intensive": wg.gpu_intensive,
}

BASE_TYPES = [
    "normal",
    "cpu_intensive",
    "memory_intensive",
    "disk_intensive",
    "network_intensive",
    "bursty",
    "stress",
]

INTENSITY_LEVELS = wg.INTENSITY_LEVELS  # ["low", "medium", "high"]

MIN_SAMPLE_FRACTION = 0.8   # a run must yield at least 80% of expected samples
GEN_PREMATURE_FRACTION = 0.9  # generator must survive at least 90% of duration
POLL_INTERVAL_S = 1.0

# Final model-ready schema: matches the reference merged_data_model_ready.csv
# (system-wide metrics only; always-zero fields on macOS - memory_cached_mb,
# network error/drop counters - are dropped), plus the extra run metadata
# this production-grade design introduces (repeat_index, intensity, machine).
FINAL_COLUMNS = [
    "run_id",
    "experiment_id",
    "workload_id",
    "workload_type",
    "repeat_index",
    "intensity",
    "machine",
    "timestamp",
    "sample_number",
    "elapsed_seconds",
    "cpu_percent",
    "cpu_frequency_mhz",
    "load_1m",
    "cpu_core_avg",
    "cpu_core_max",
    "gpu_percent",
    "memory_percent",
    "memory_used_mb",
    "memory_available_mb",
    "swap_percent",
    "swap_used_mb",
    "disk_read_mbps",
    "disk_write_mbps",
    "disk_usage_percent",
    "network_rx_mbps",
    "network_tx_mbps",
    "network_packets_sent",
    "network_packets_recv",
]


class RunFailure(Exception):
    """Raised when a single run fails validation - fatal for the whole experiment."""


def build_workload_list(include_gpu):
    types = list(BASE_TYPES)
    if include_gpu:
        types.append("gpu_intensive")
    return types


def build_run_plan(workload_types, runs_per_type, seed):
    rnd = random.Random(seed)
    plan = []

    for wt in workload_types:
        levels = (INTENSITY_LEVELS * ((runs_per_type // len(INTENSITY_LEVELS)) + 1))[:runs_per_type]
        rnd.shuffle(levels)

        for i, level in enumerate(levels):
            plan.append({
                "workload_type": wt,
                "repeat_index": i,
                "intensity": level,
            })

    rnd.shuffle(plan)
    return plan


def default_output_dir():
    if platform.system() == "Windows" and os.path.exists("D:\\"):
        return r"D:\HPE\workload-ai-agent\data\raw"
    return os.path.join(os.path.expanduser("~"), "HPE", "workload-ai-agent", "data", "raw")


def experiment_config_path(output_dir, experiment_id):
    return os.path.join(output_dir, f"experiment_config_{experiment_id}.json")


def write_experiment_config(output_dir, experiment_id, config):
    """
    Saves the exact settings an experiment was started with, so --resume can
    later rebuild the IDENTICAL run plan (same seed -> same shuffled order and
    intensity assignments) instead of guessing at what the original flags were.
    """
    path = experiment_config_path(output_dir, experiment_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)
    return path


def load_experiment_config(output_dir, experiment_id):
    path = experiment_config_path(output_dir, experiment_id)
    if not os.path.exists(path):
        raise RunFailure(
            f"cannot resume '{experiment_id}': no config file found at {path} "
            f"(only experiments started with this version of the script, which "
            f"saves this file automatically, can be resumed)"
        )
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def open_folder(path):
    try:
        system = platform.system()
        if system == "Darwin":
            subprocess.run(["open", path])
        elif system == "Windows":
            os.startfile(path)  # noqa: this branch only runs on Windows
        else:
            subprocess.run(["xdg-open", path])
    except Exception as e:
        print(f"(could not auto-open folder: {e})")


def reveal_file(path):
    """
    Opens a file browser with `path` selected/highlighted (not just the
    parent folder open), so the user lands directly on the finished CSV.
    Returns True if a file-browser command was launched successfully;
    False means the caller should fall back to printing a clickable link.
    """
    system = platform.system()

    try:
        if system == "Darwin":
            result = subprocess.run(["open", "-R", path])
            return result.returncode == 0

        if system == "Windows":
            # explorer.exe frequently returns a non-zero code even when it
            # succeeds, so a clean subprocess start (no exception) counts
            # as success here.
            subprocess.run(["explorer", f"/select,{path}"])
            return True

        subprocess.run(["xdg-open", os.path.dirname(path)])
        return True

    except Exception:
        return False


def check_output_dir_writable(output_dir):
    probe = os.path.join(output_dir, ".write_test")
    try:
        os.makedirs(output_dir, exist_ok=True)
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
    except OSError as e:
        raise RunFailure(f"output directory '{output_dir}' is not writable ({e})")


def kill_process_tree(collector_proc, gen_proc):
    try:
        if collector_proc is not None and collector_proc.poll() is None:
            collector_proc.kill()
            collector_proc.wait(timeout=5)
    except Exception:
        pass

    try:
        if gen_proc is not None and gen_proc.is_alive():
            gen_proc.terminate()
            gen_proc.join(timeout=5)
    except Exception:
        pass


def write_progress_checkpoint(output_dir, experiment_id, status, completed, total,
                               elapsed_s, eta_s, last_run_id=None, detail=None):
    """
    Writes a small JSON checkpoint file after every run so progress can be
    checked by opening a file, without needing to watch the terminal live.
    Written atomically (write to temp file, then replace) so a reader never
    sees a half-written file.
    """
    path = os.path.join(output_dir, f"progress_{experiment_id}.json")
    tmp_path = path + ".tmp"

    payload = {
        "status": status,  # "running" | "complete" | "failed" | "interrupted"
        "completed_runs": completed,
        "total_runs": total,
        "percent_complete": round(100 * completed / total, 1) if total else 0,
        "elapsed_minutes": round(elapsed_s / 60, 1),
        "eta_minutes_remaining": round(eta_s / 60, 1) if eta_s is not None else None,
        "last_run_id": last_run_id,
        "detail": detail,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }

    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, path)
    except OSError:
        pass  # progress checkpoint is a convenience, never fatal

    return path


def count_csv_rows(path):
    if not os.path.exists(path):
        return -1
    with open(path, newline="", encoding="utf-8") as f:
        return max(0, sum(1 for _ in f) - 1)  # minus header


def run_one(python_exe, output_dir, experiment_id, wt, repeat_index, intensity,
            duration, interval, process_interval):

    run_id = f"W-{wt}-r{repeat_index}-{intensity}"
    start_ts = datetime.now().isoformat(timespec="seconds")
    run_start = time.monotonic()

    gen_proc = multiprocessing.Process(
        target=GENERATORS[wt],
        args=(duration,),
        kwargs={"intensity": intensity},
        name=f"gen-{run_id}",
        # NOT daemon: several generators (stress, cpu_intensive) spawn their
        # own worker sub-processes, and Python forbids daemonic processes
        # from having children. Lifecycle is instead handled explicitly via
        # kill_process_tree() on every failure/interrupt path below, and a
        # normal join() on the success path.
        daemon=False,
    )
    gen_proc.start()

    cmd = [
        python_exe, COLLECTOR,
        "--experiment", experiment_id,
        "--workload-id", run_id,
        "--workload-type", wt,
        "--interval", str(interval),
        "--process-interval", str(process_interval),
        "--duration", str(duration),
        "--output-dir", output_dir,
    ]

    log_dir = os.path.join(output_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"{run_id}.log")

    log_f = open(log_path, "w", encoding="utf-8")
    collector_proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT)

    try:
        while True:
            ret = collector_proc.poll()
            if ret is not None:
                break

            elapsed_run = time.monotonic() - run_start

            if not gen_proc.is_alive() and elapsed_run < duration * GEN_PREMATURE_FRACTION:
                kill_process_tree(collector_proc, gen_proc)
                raise RunFailure(
                    f"load generator for {run_id} exited prematurely after "
                    f"{elapsed_run:.1f}s of {duration}s (exit code {gen_proc.exitcode}) - "
                    f"the collector was still labeling data as '{wt}' with no real load "
                    f"behind it, so this run is discarded and the experiment is stopped"
                )

            time.sleep(POLL_INTERVAL_S)

    except KeyboardInterrupt:
        kill_process_tree(collector_proc, gen_proc)
        raise

    finally:
        log_f.close()

    if collector_proc.returncode != 0:
        kill_process_tree(collector_proc, gen_proc)
        raise RunFailure(
            f"collector for {run_id} exited with code {collector_proc.returncode} - "
            f"it validates its own sample count internally and fails on overload / I/O "
            f"errors; see its printed output here for the exact reason: {log_path}"
        )

    gen_proc.join(timeout=15)
    if gen_proc.exitcode not in (0, None):
        raise RunFailure(
            f"load generator for {run_id} finished with a non-zero exit code "
            f"({gen_proc.exitcode}) - the load it produced during this run cannot "
            f"be trusted"
        )

    end_ts = datetime.now().isoformat(timespec="seconds")
    actual_duration = round(time.monotonic() - run_start, 2)

    base = f"{experiment_id}_{run_id}_{wt}"
    system_csv = os.path.join(output_dir, "system", base + ".csv")
    process_csv = os.path.join(output_dir, "processes", base + "_processes.csv")

    expected_samples = int(duration / interval)
    actual_samples = count_csv_rows(system_csv)

    if actual_samples < 0:
        raise RunFailure(f"expected system CSV for {run_id} was not created: {system_csv}")

    if actual_samples < expected_samples * MIN_SAMPLE_FRACTION:
        raise RunFailure(
            f"system CSV for {run_id} has only {actual_samples}/{expected_samples} "
            f"expected rows - data for this run is incomplete/unreliable "
            f"(collector log: {log_path})"
        )

    return {
        "run_id": run_id,
        "workload_type": wt,
        "repeat_index": repeat_index,
        "intensity": intensity,
        "planned_duration_s": duration,
        "interval_s": interval,
        "process_interval_s": process_interval,
        "start_timestamp": start_ts,
        "end_timestamp": end_ts,
        "actual_duration_s": actual_duration,
        "system_csv": system_csv,
        "process_csv": process_csv,
        "actual_samples": actual_samples,
    }


def run_preflight_checks(output_dir, workload_types, plan, args):
    """
    Verifies the environment BEFORE spending 45+ minutes on a real run.
    Prints OK/FAIL per check and returns True only if every check passed.
    """
    print("=" * 70)
    print("PRE-RUN CHECKS")
    print("=" * 70)

    ok = True

    def report(label, passed, detail=""):
        nonlocal ok
        status = "OK" if passed else "FAIL"
        print(f"{label:<28}: {status}" + (f"  ({detail})" if detail else ""))
        if not passed:
            ok = False

    # Python version
    report(
        "Python version",
        sys.version_info >= (3, 8),
        platform.python_version(),
    )

    # psutil available
    try:
        import psutil
        report("psutil dependency", True, f"v{psutil.__version__}")
    except ImportError:
        report("psutil dependency", False, "run: pip install psutil")

    # required sibling files present
    for fname in ("hpe_collector.py", "hpe_workload_generators.py"):
        fpath = os.path.join(HERE, fname)
        report(fname, os.path.exists(fpath), fpath if not os.path.exists(fpath) else "")

    # output directory writable
    try:
        check_output_dir_writable(output_dir)
        report("Output directory", True, output_dir)
    except RunFailure as e:
        report("Output directory", False, str(e))

    # free disk space
    try:
        import shutil as _shutil
        probe_dir = output_dir if os.path.isdir(output_dir) else os.path.dirname(output_dir) or "."
        free_gb = _shutil.disk_usage(probe_dir).free / (1024 ** 3)
        report("Free disk space", free_gb >= 1.0, f"{free_gb:.1f} GB free")
    except Exception as e:
        report("Free disk space", False, str(e))

    # CPU / memory visibility (sanity that psutil can actually read this machine)
    try:
        import psutil
        mem_gb = psutil.virtual_memory().available / (1024 ** 3)
        report("CPU / memory read", True, f"{os.cpu_count()} cores, {mem_gb:.1f} GB available")
    except Exception as e:
        report("CPU / memory read", False, str(e))

    # loopback socket (needed by network_intensive)
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        s.close()
        report("Loopback network", True)
    except Exception as e:
        report("Loopback network", False, str(e))

    # GPU acceleration - informational only, never blocks READY status:
    # gpu_intensive always has a fallback chain (torch/CUDA -> WebGL -> CPU),
    # and the real run auto-installs torch if it's missing, so this is just
    # telling the operator what to expect, not a pass/fail gate.
    if "gpu_intensive" in workload_types:
        try:
            import torch
            if torch.cuda.is_available():
                print(f"{'GPU acceleration':<28}: torch/CUDA available ({torch.cuda.get_device_name(0)})")
            else:
                print(f"{'GPU acceleration':<28}: torch installed, no CUDA device - will use WebGL fallback")
        except ImportError:
            print(f"{'GPU acceleration':<28}: torch not installed - will auto-install on the real run "
                  f"(needs internet; falls back to WebGL if that fails)")

    print("-" * 70)
    print(f"Workload types    : {len(workload_types)} -> {', '.join(workload_types)}")
    print(f"Planned runs      : {len(plan)}")
    print(f"Est. wall time    : ~{(len(plan) * (args.duration + args.cooldown)) / 60:.1f} min")
    print(f"Est. system rows  : {len(plan) * int(args.duration / args.interval)}")

    print("=" * 70)
    print("STATUS: READY TO RUN" if ok else "STATUS: NOT READY - fix the FAIL item(s) above")
    print("=" * 70)

    return ok


def ensure_gpu_stack(workload_types):
    """
    If gpu_intensive is in the plan and PyTorch isn't installed, download and
    install it now (one-time, needs internet) so gpu_intensive can drive a
    real GPU via CUDA instead of the WebGL/CPU fallback. Never fatal: if the
    install fails for any reason (no internet, no matching GPU/driver), the
    experiment continues and gpu_intensive falls back automatically on its
    own (see hpe_workload_generators.gpu_intensive).
    """
    if "gpu_intensive" not in workload_types:
        return

    try:
        import torch

        if torch.cuda.is_available():
            print(f"\nGPU acceleration  : torch/CUDA already available ({torch.cuda.get_device_name(0)})")
        else:
            print("\nGPU acceleration  : torch installed, no CUDA device detected - "
                  "gpu_intensive will use the WebGL fallback")
        return

    except ImportError:
        pass

    print("\nGPU acceleration  : PyTorch not found - installing it now")
    print("                    (one-time download, needs internet, can take several minutes)")

    try:
        result = subprocess.run([sys.executable, "-m", "pip", "install", "torch"], timeout=1800)
    except Exception as e:
        print(f"                    install failed ({e}) - gpu_intensive will use the WebGL fallback instead")
        return

    if result.returncode != 0:
        print("                    install failed - gpu_intensive will use the WebGL fallback instead")
        return

    try:
        import torch  # first import attempt above failed, so this is a fresh import post-install

        if torch.cuda.is_available():
            print(f"                    installed successfully - gpu_intensive will use real GPU "
                  f"via CUDA ({torch.cuda.get_device_name(0)})")
        else:
            print("                    installed successfully, but no CUDA device detected on this "
                  "machine - gpu_intensive will use the WebGL fallback")
    except Exception as e:
        print(f"                    torch installed but could not be verified ({e}) - "
              f"gpu_intensive will use the WebGL fallback")


def merge_results(manifest_rows, output_dir, experiment_id, machine_tag):
    merged_path = os.path.join(output_dir, f"merged_data_model_ready_{experiment_id}.csv")
    total_rows = 0

    with open(merged_path, "w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=FINAL_COLUMNS)
        writer.writeheader()

        for run in manifest_rows:
            system_csv = run["system_csv"]

            if not os.path.exists(system_csv):
                # Should be unreachable - run_one() already validated this file
                # exists before the run was accepted into manifest_rows.
                raise RunFailure(f"system CSV vanished before merge: {system_csv}")

            with open(system_csv, newline="", encoding="utf-8") as in_f:
                reader = csv.DictReader(in_f)

                for row in reader:
                    writer.writerow({
                        "run_id": f"{run['experiment_id']}_{run['run_id']}_{run['workload_type']}",
                        "experiment_id": row.get("experiment_id"),
                        "workload_id": row.get("workload_id"),
                        "workload_type": row.get("workload_type"),
                        "repeat_index": run["repeat_index"],
                        "intensity": run["intensity"],
                        "machine": machine_tag,
                        "timestamp": row.get("timestamp"),
                        "sample_number": row.get("sample_number"),
                        "elapsed_seconds": row.get("elapsed_seconds"),
                        "cpu_percent": row.get("cpu_percent"),
                        "cpu_frequency_mhz": row.get("cpu_frequency_mhz"),
                        "load_1m": row.get("load_1m"),
                        "cpu_core_avg": row.get("cpu_core_avg"),
                        "cpu_core_max": row.get("cpu_core_max"),
                        "gpu_percent": row.get("gpu_percent"),
                        "memory_percent": row.get("memory_percent"),
                        "memory_used_mb": row.get("memory_used_mb"),
                        "memory_available_mb": row.get("memory_available_mb"),
                        "swap_percent": row.get("swap_percent"),
                        "swap_used_mb": row.get("swap_used_mb"),
                        "disk_read_mbps": row.get("disk_read_mbps"),
                        "disk_write_mbps": row.get("disk_write_mbps"),
                        "disk_usage_percent": row.get("disk_usage_percent"),
                        "network_rx_mbps": row.get("network_rx_mbps"),
                        "network_tx_mbps": row.get("network_tx_mbps"),
                        "network_packets_sent": row.get("network_packets_sent"),
                        "network_packets_recv": row.get("network_packets_recv"),
                    })
                    total_rows += 1

    if total_rows == 0:
        raise RunFailure("merge produced zero rows - refusing to hand back an empty dataset")

    return merged_path, total_rows


def parse_args():
    parser = argparse.ArgumentParser()

    parser.add_argument("--runs-per-type", type=int, default=4)
    parser.add_argument("--duration", type=int, default=100)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--process-interval", type=float, default=5.0)
    parser.add_argument("--cooldown", type=float, default=15.0)
    parser.add_argument(
        "--max-retries", type=int, default=1,
        help="If a run fails validation (e.g. system overload under high-intensity "
             "stress), retry the SAME run this many times before aborting the whole "
             "experiment. Default 1 (one retry). The retried run still gets full "
             "validation - a retry never lowers the data-integrity bar.",
    )
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--experiment", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run pre-flight checks only (no workloads run, no data collected) and exit.",
    )
    parser.add_argument(
        "--resume", default=None, metavar="EXPERIMENT_ID",
        help="Continue a previous experiment that stopped partway through (e.g. "
             "EXPPROD-WIN-20260905-160513, from an earlier FATAL message or the "
             "manifest filename). Skips every run already in that experiment's "
             "manifest and only executes what's left, using that experiment's "
             "ORIGINAL settings (seed/duration/interval/etc - any of those flags "
             "passed alongside --resume are ignored, to keep the run plan identical).",
    )

    parser.add_argument(
        "--include-gpu",
        dest="include_gpu",
        action="store_true",
        default=(platform.system() == "Windows"),
    )
    parser.add_argument("--no-gpu", dest="include_gpu", action="store_false")

    args = parser.parse_args()

    if args.runs_per_type < 1:
        print("ERROR: --runs-per-type must be >= 1")
        sys.exit(1)

    if args.duration <= 0:
        print("ERROR: --duration must be > 0")
        sys.exit(1)

    if args.interval <= 0:
        print("ERROR: --interval must be > 0")
        sys.exit(1)

    if args.process_interval <= 0:
        print("ERROR: --process-interval must be > 0")
        sys.exit(1)

    if args.cooldown < 0:
        print("ERROR: --cooldown must be >= 0")
        sys.exit(1)

    if args.max_retries < 0:
        print("ERROR: --max-retries must be >= 0")
        sys.exit(1)

    return args


def main():
    args = parse_args()

    if not os.path.exists(COLLECTOR):
        print(f"ERROR: hpe_collector.py not found next to this script ({COLLECTOR})")
        sys.exit(1)

    system = platform.system()
    machine_tag = {"Windows": "WIN", "Darwin": "MAC"}.get(system, system.upper())
    output_dir = os.path.abspath(os.path.expanduser(args.output_dir or default_output_dir()))

    resuming = args.resume is not None

    if resuming:
        experiment_id = args.resume
        try:
            config = load_experiment_config(output_dir, experiment_id)
        except RunFailure as e:
            print(f"FATAL: {e}")
            sys.exit(1)

        seed = config["seed"]
        runs_per_type = config["runs_per_type"]
        duration = config["duration"]
        interval = config["interval"]
        process_interval = config["process_interval"]
        cooldown = config["cooldown"]
        max_retries = config["max_retries"]
        include_gpu = config["include_gpu"]

        print(f"Resuming experiment '{experiment_id}' with its ORIGINAL settings "
              f"(seed {seed}, {runs_per_type} runs/type, {duration}s/run) - any "
              f"conflicting flags passed alongside --resume are ignored.\n")

    else:
        seed = args.seed if args.seed is not None else random.randint(0, 2**31 - 1)
        run_start_stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        experiment_id = args.experiment or f"EXPPROD-{machine_tag}-{run_start_stamp}"
        runs_per_type = args.runs_per_type
        duration = args.duration
        interval = args.interval
        process_interval = args.process_interval
        cooldown = args.cooldown
        max_retries = args.max_retries
        include_gpu = args.include_gpu

    workload_types = build_workload_list(include_gpu)
    plan = build_run_plan(workload_types, runs_per_type, seed)

    if args.check:
        ok = run_preflight_checks(output_dir, workload_types, plan, args)
        sys.exit(0 if ok else 1)

    try:
        check_output_dir_writable(output_dir)
    except RunFailure as e:
        print(f"FATAL: {e}")
        sys.exit(1)

    ensure_gpu_stack(workload_types)

    manifest_path = os.path.join(output_dir, f"run_manifest_{experiment_id}.csv")
    manifest_fields = [
        "run_index", "run_id", "machine", "experiment_id",
        "workload_type", "repeat_index", "intensity",
        "planned_duration_s", "interval_s", "process_interval_s",
        "start_timestamp", "end_timestamp", "actual_duration_s",
        "actual_samples", "system_csv", "process_csv",
    ]

    manifest_rows = []
    completed_keys = set()

    if resuming:
        if not os.path.exists(manifest_path):
            print(f"FATAL: cannot resume - manifest not found: {manifest_path}")
            sys.exit(1)

        with open(manifest_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                row["repeat_index"] = int(row["repeat_index"])
                row["actual_samples"] = int(row["actual_samples"])
                manifest_rows.append(row)
                completed_keys.add((row["workload_type"], row["repeat_index"]))
    else:
        write_experiment_config(output_dir, experiment_id, {
            "seed": seed, "runs_per_type": runs_per_type, "duration": duration,
            "interval": interval, "process_interval": process_interval,
            "cooldown": cooldown, "max_retries": max_retries, "include_gpu": include_gpu,
        })

    remaining_plan = [r for r in plan if (r["workload_type"], r["repeat_index"]) not in completed_keys]

    total_runs = len(plan)
    already_done = len(completed_keys)
    samples_per_run = int(duration / interval)
    est_system_rows = total_runs * samples_per_run
    est_wall_seconds = len(remaining_plan) * (duration + cooldown)

    print("=" * 70)
    print("HPE PRODUCTION-GRADE TELEMETRY COLLECTION")
    print("=" * 70)
    print(f"Machine           : {system} ({platform.machine()})")
    print(f"Experiment        : {experiment_id}")
    print(f"Seed              : {seed}")
    print(f"Workload types    : {len(workload_types)} -> {', '.join(workload_types)}")
    print(f"Runs per type     : {runs_per_type}  (total runs: {total_runs}, "
          f"already done: {already_done}, remaining: {len(remaining_plan)})")
    print(f"Duration/run      : {duration}s | interval {interval}s | cooldown {cooldown}s")
    print(f"Est. system rows  : {est_system_rows}")
    print(f"Est. wall time    : ~{est_wall_seconds/60:.1f} min for remaining runs "
          f"(runs are SEQUENTIAL on this machine)")
    print(f"Output dir        : {output_dir}")
    print("=" * 70)

    python_exe = sys.executable
    overall_start = time.monotonic()
    manifest_mode = "a" if (resuming and os.path.exists(manifest_path)) else "w"

    try:
        with open(manifest_path, manifest_mode, newline="", encoding="utf-8") as mf:
            writer = csv.DictWriter(mf, fieldnames=manifest_fields)
            if manifest_mode == "w":
                writer.writeheader()

            for offset, run in enumerate(remaining_plan):
                idx = already_done + offset
                wt = run["workload_type"]
                repeat_index = run["repeat_index"]
                intensity = run["intensity"]

                print(f"\n[{idx + 1}/{total_runs}] {wt} | repeat {repeat_index} | intensity {intensity}")

                result = None

                for attempt in range(1, max_retries + 2):  # +1 initial attempt, +1 for range end
                    try:
                        result = run_one(
                            python_exe, output_dir, experiment_id, wt, repeat_index, intensity,
                            duration, interval, process_interval,
                        )
                        break
                    except RunFailure as e:
                        if attempt <= max_retries:
                            print(f"  attempt {attempt} failed ({e}) - retrying "
                                  f"({max_retries - attempt + 1} retr{'y' if max_retries - attempt == 0 else 'ies'} left)")
                            time.sleep(min(cooldown, 15))
                        else:
                            raise

                print(f"  OK - {result['actual_samples']} samples collected")

                elapsed_so_far = time.monotonic() - overall_start
                avg_per_run = elapsed_so_far / (offset + 1)
                remaining_runs = len(remaining_plan) - (offset + 1)
                eta_s = avg_per_run * remaining_runs
                percent = round(100 * (idx + 1) / total_runs, 1)

                print(
                    f"  Checkpoint: {idx + 1}/{total_runs} runs done ({percent}%) | "
                    f"elapsed {elapsed_so_far/60:.1f} min | "
                    f"ETA {eta_s/60:.1f} min remaining"
                )

                write_progress_checkpoint(
                    output_dir, experiment_id, "running",
                    completed=idx + 1, total=total_runs,
                    elapsed_s=elapsed_so_far, eta_s=eta_s,
                    last_run_id=result["run_id"],
                    detail=f"{wt} (repeat {repeat_index}, {intensity})",
                )

                manifest_row = {
                    "run_index": idx,
                    "run_id": result["run_id"],
                    "machine": machine_tag,
                    "experiment_id": experiment_id,
                    "workload_type": wt,
                    "repeat_index": repeat_index,
                    "intensity": intensity,
                    "planned_duration_s": duration,
                    "interval_s": interval,
                    "process_interval_s": process_interval,
                    "start_timestamp": result["start_timestamp"],
                    "end_timestamp": result["end_timestamp"],
                    "actual_duration_s": result["actual_duration_s"],
                    "actual_samples": result["actual_samples"],
                    "system_csv": result["system_csv"],
                    "process_csv": result["process_csv"],
                }

                writer.writerow(manifest_row)
                mf.flush()
                manifest_rows.append({**manifest_row, "experiment_id": experiment_id})

                if idx < total_runs - 1 and cooldown > 0:
                    print(f"  cooldown {cooldown}s...")
                    time.sleep(cooldown)

    except RunFailure as e:
        elapsed_so_far = time.monotonic() - overall_start
        write_progress_checkpoint(
            output_dir, experiment_id, "failed",
            completed=len(manifest_rows), total=total_runs,
            elapsed_s=elapsed_so_far, eta_s=None, detail=str(e),
        )
        print("\n" + "=" * 70)
        print("FATAL: EXPERIMENT STOPPED - DATA INTEGRITY CHECK FAILED")
        print("=" * 70)
        print(f"Reason         : {e}")
        print(f"Runs completed : {len(manifest_rows)}/{total_runs} (kept, individually valid)")
        print(f"Partial manifest (valid runs only): {manifest_path}")
        print("No merged CSV was produced - re-run once the cause above is fixed.")
        print("=" * 70)
        sys.exit(1)

    except KeyboardInterrupt:
        elapsed_so_far = time.monotonic() - overall_start
        write_progress_checkpoint(
            output_dir, experiment_id, "interrupted",
            completed=len(manifest_rows), total=total_runs,
            elapsed_s=elapsed_so_far, eta_s=None, detail="stopped by user (Ctrl+C)",
        )
        print("\n" + "=" * 70)
        print("STOPPED BY USER (Ctrl+C)")
        print("=" * 70)
        print(f"Runs completed : {len(manifest_rows)}/{total_runs} (kept, individually valid)")
        print(f"Partial manifest (valid runs only): {manifest_path}")
        print("No merged CSV was produced.")
        print("=" * 70)
        sys.exit(1)

    overall_elapsed = time.monotonic() - overall_start

    print("\nAll runs validated. Merging into a single model-ready CSV...")

    try:
        merged_path, total_rows = merge_results(manifest_rows, output_dir, experiment_id, machine_tag)
    except RunFailure as e:
        print(f"\nFATAL: merge step failed: {e}")
        sys.exit(1)

    expected_total = sum(r["actual_samples"] for r in manifest_rows)
    if total_rows != expected_total:
        print(
            f"\nFATAL: merged row count ({total_rows}) does not match the sum of "
            f"validated per-run samples ({expected_total}) - refusing to hand back "
            f"a mismatched dataset."
        )
        sys.exit(1)

    write_progress_checkpoint(
        output_dir, experiment_id, "complete",
        completed=total_runs, total=total_runs,
        elapsed_s=overall_elapsed, eta_s=0,
        detail=f"merged CSV: {merged_path}",
    )

    print("\n" + "=" * 70)
    print("DATA COLLECTION COMPLETE")
    print("=" * 70)
    print(f"Total runs        : {total_runs} (all validated)")
    print(f"Total merged rows : {total_rows}")
    print(f"Elapsed time      : {overall_elapsed/60:.1f} min")
    print(f"Merged CSV        : {merged_path}")
    print(f"Run manifest      : {manifest_path}")
    print(f"Raw data folder   : {output_dir}")
    print("=" * 70)

    opened = reveal_file(merged_path)
    if not opened:
        from pathlib import Path
        print(
            "\n(Could not auto-open a file browser here - open this file manually:)\n"
            f"  {merged_path}\n"
            f"  {Path(merged_path).as_uri()}"
        )

    sys.exit(0)


if __name__ == "__main__":
    main()
