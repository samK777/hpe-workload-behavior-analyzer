# -*- coding: utf-8 -*-
"""
Standalone gpu_intensive-only collection run. Reuses hpe_collector.py
exactly as hpe_run_experiment.py does, so the output is drop-in
compatible with the main pipeline's schema and can be merged into an
existing merged_data_model_ready_*.csv (matching columns, same
FINAL_COLUMNS order).

Produces:
  - one system CSV + one process CSV per repeat (raw, in <output-dir>)
  - a run_manifest_GPU-ONLY-<timestamp>.csv
  - a merged_data_model_ready_GPU-ONLY-<timestamp>.csv containing only
    the gpu_intensive rows, ready to concatenate onto the existing
    merged CSV from the full production run.

Usage:
  python hpe_run_gpu_only.py --repeats 4 --duration 100
"""

import os
import sys
import csv
import time
import argparse
import subprocess
import multiprocessing
from datetime import datetime

import hpe_workload_generators as wg
from hpe_run_experiment import FINAL_COLUMNS, INTENSITY_LEVELS

HERE = os.path.dirname(os.path.abspath(__file__))
COLLECTOR = os.path.join(HERE, "hpe_collector.py")


def run_one(repeat_index, intensity, duration, interval, process_interval, output_dir, experiment_id, machine_tag):
    run_id = f"W-gpu_intensive-r{repeat_index}-{intensity}"
    start_ts = datetime.now().isoformat(timespec="seconds")
    run_start = time.monotonic()

    gen_proc = multiprocessing.Process(
        target=wg.gpu_intensive,
        args=(duration,),
        kwargs={"intensity": intensity},
        name=f"gen-{run_id}",
        daemon=False,
    )
    gen_proc.start()

    cmd = [
        sys.executable, COLLECTOR,
        "--experiment", experiment_id,
        "--workload-id", run_id,
        "--workload-type", "gpu_intensive",
        "--interval", str(interval),
        "--process-interval", str(process_interval),
        "--duration", str(duration),
        "--output-dir", output_dir,
    ]

    log_dir = os.path.join(output_dir, "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"{run_id}.log")

    with open(log_path, "w", encoding="utf-8") as log_f:
        collector_proc = subprocess.run(cmd, stdout=log_f, stderr=subprocess.STDOUT)

    gen_proc.join(timeout=15)

    end_ts = datetime.now().isoformat(timespec="seconds")
    actual_duration = round(time.monotonic() - run_start, 2)

    base = f"{experiment_id}_{run_id}_gpu_intensive"
    system_csv = os.path.join(output_dir, "system", base + ".csv")
    process_csv = os.path.join(output_dir, "processes", base + "_processes.csv")

    ok = collector_proc.returncode == 0 and os.path.exists(system_csv)

    actual_samples = 0
    if os.path.exists(system_csv):
        with open(system_csv, newline="", encoding="utf-8") as f:
            actual_samples = sum(1 for _ in csv.DictReader(f))

    return {
        "ok": ok,
        "run_index": repeat_index,
        "run_id": run_id,
        "machine": machine_tag,
        "experiment_id": experiment_id,
        "workload_type": "gpu_intensive",
        "repeat_index": repeat_index,
        "intensity": intensity,
        "planned_duration_s": duration,
        "interval_s": interval,
        "process_interval_s": process_interval,
        "start_timestamp": start_ts,
        "end_timestamp": end_ts,
        "actual_duration_s": actual_duration,
        "actual_samples": actual_samples,
        "system_csv": system_csv,
        "process_csv": process_csv,
        "log_path": log_path,
        "returncode": collector_proc.returncode,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--duration", type=int, default=100)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--process-interval", type=float, default=5.0)
    parser.add_argument("--cooldown", type=float, default=15.0)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--machine", default="WIN")
    args = parser.parse_args()

    from hpe_collector import DEFAULT_OUTPUT_DIR
    output_dir = args.output_dir or DEFAULT_OUTPUT_DIR
    os.makedirs(os.path.join(output_dir, "system"), exist_ok=True)
    os.makedirs(os.path.join(output_dir, "processes"), exist_ok=True)
    os.makedirs(os.path.join(output_dir, "logs"), exist_ok=True)

    experiment_id = f"GPU-ONLY-{args.machine}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    levels = (INTENSITY_LEVELS * ((args.repeats // len(INTENSITY_LEVELS)) + 1))[:args.repeats]

    print("=" * 70)
    print("GPU-INTENSIVE-ONLY COLLECTION")
    print("=" * 70)
    print(f"Experiment     : {experiment_id}")
    print(f"Repeats        : {args.repeats}  -> intensities: {levels}")
    print(f"Duration/run   : {args.duration}s")
    print(f"Output dir     : {output_dir}")
    print("=" * 70)

    results = []
    for i, intensity in enumerate(levels):
        print(f"\n[{i + 1}/{args.repeats}] gpu_intensive | repeat {i} | intensity {intensity}")
        r = run_one(i, intensity, args.duration, args.interval, args.process_interval,
                    output_dir, experiment_id, args.machine)
        results.append(r)
        if r["ok"]:
            print(f"  OK - {r['actual_samples']} samples collected")
        else:
            print(f"  FAILED (exit code {r['returncode']}) - see {r['log_path']}")

        if i < args.repeats - 1:
            print(f"  cooldown {args.cooldown}s...")
            time.sleep(args.cooldown)

    ok_results = [r for r in results if r["ok"]]

    manifest_path = os.path.join(output_dir, f"run_manifest_{experiment_id}.csv")
    manifest_fields = [
        "run_index", "run_id", "machine", "experiment_id", "workload_type",
        "repeat_index", "intensity", "planned_duration_s", "interval_s",
        "process_interval_s", "start_timestamp", "end_timestamp",
        "actual_duration_s", "actual_samples", "system_csv", "process_csv",
    ]
    with open(manifest_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=manifest_fields)
        writer.writeheader()
        for r in ok_results:
            writer.writerow({k: r[k] for k in manifest_fields})

    merged_path = os.path.join(output_dir, f"merged_data_model_ready_{experiment_id}.csv")
    total_rows = 0
    gpu_final_columns = list(FINAL_COLUMNS)
    if "gpu_percent" not in gpu_final_columns:
        insert_at = gpu_final_columns.index("cpu_core_max") + 1
        gpu_final_columns.insert(insert_at, "gpu_percent")
    with open(merged_path, "w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=gpu_final_columns)
        writer.writeheader()
        for r in ok_results:
            with open(r["system_csv"], newline="", encoding="utf-8") as in_f:
                for row in csv.DictReader(in_f):
                    writer.writerow({
                        "run_id": f"{r['experiment_id']}_{r['run_id']}_gpu_intensive",
                        "experiment_id": row.get("experiment_id"),
                        "workload_id": row.get("workload_id"),
                        "workload_type": row.get("workload_type"),
                        "repeat_index": r["repeat_index"],
                        "intensity": r["intensity"],
                        "machine": r["machine"],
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

    print("\n" + "=" * 70)
    print("GPU-INTENSIVE-ONLY COLLECTION COMPLETE")
    print("=" * 70)
    print(f"Runs completed   : {len(ok_results)}/{args.repeats}")
    print(f"Total rows       : {total_rows}")
    print(f"Manifest         : {manifest_path}")
    print(f"Merged CSV       : {merged_path}")
    print("=" * 70)
    print("\nTo merge into your existing dataset: concatenate this merged CSV's")
    print("data rows (skip its header) onto the end of your existing")
    print("merged_data_model_ready_*.csv - the column order (FINAL_COLUMNS)")
    print("is identical, so a plain row-append works.")

    sys.exit(0 if len(ok_results) == args.repeats else 1)


if __name__ == "__main__":
    main()
