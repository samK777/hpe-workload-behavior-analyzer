# -*- coding: utf-8 -*-
"""
Rebuilds the model-ready merged CSV from an existing run_manifest_*.csv,
WITHOUT re-running any workloads. Use this whenever an experiment stops
partway through (e.g. one run failed the data-integrity check) so the runs
that already completed successfully aren't wasted.

Only ever reads runs that are already in the manifest - which only contains
runs that individually passed full validation - so nothing unvalidated gets
into the salvaged CSV.

Usage:
    python hpe_salvage_merge.py <path-to-run_manifest_....csv>
"""

import os
import sys
import csv

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hpe_run_experiment import FINAL_COLUMNS  # noqa: E402


def main():
    if len(sys.argv) != 2:
        print("Usage: python hpe_salvage_merge.py <run_manifest_....csv>")
        sys.exit(1)

    manifest_path = sys.argv[1]

    if not os.path.exists(manifest_path):
        print(f"ERROR: manifest not found: {manifest_path}")
        sys.exit(1)

    with open(manifest_path, newline="", encoding="utf-8") as f:
        manifest_rows = list(csv.DictReader(f))

    if not manifest_rows:
        print("ERROR: manifest is empty - nothing to salvage")
        sys.exit(1)

    output_dir = os.path.dirname(os.path.abspath(manifest_path))
    experiment_id = manifest_rows[0]["experiment_id"]
    merged_path = os.path.join(output_dir, f"merged_data_model_ready_{experiment_id}_SALVAGED.csv")

    total_rows = 0
    skipped_runs = 0

    with open(merged_path, "w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=FINAL_COLUMNS)
        writer.writeheader()

        for run in manifest_rows:
            system_csv = run["system_csv"]

            if not os.path.exists(system_csv):
                print(f"  warning: missing {system_csv} - skipping this run")
                skipped_runs += 1
                continue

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
                        "machine": run["machine"],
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

    print("=" * 70)
    print("SALVAGE MERGE COMPLETE")
    print("=" * 70)
    print(f"Runs in manifest : {len(manifest_rows)}")
    print(f"Runs skipped     : {skipped_runs}")
    print(f"Total rows       : {total_rows}")
    print(f"Salvaged CSV     : {merged_path}")
    print("=" * 70)


if __name__ == "__main__":
    main()
