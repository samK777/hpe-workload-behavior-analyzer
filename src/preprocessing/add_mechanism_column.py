# -*- coding: utf-8 -*-
"""
Adds two columns documenting which underlying process/mechanism produced
each row, derived from hpe_workload_generators.py:

  - generator_mechanism : deterministic, exact for all 8 workload_type values
                           (read directly from the generator source code)
  - gpu_path            : ONLY for gpu_intensive rows. gpu_intensive tries
                           3 different mechanisms at runtime (real CUDA via
                           torch, a WebGL browser fallback, or a last-resort
                           CPU busy-loop). Set to "webgl_fallback" for every
                           gpu_intensive row, based on the observed console
                           message ("[gpu_intensive] opened a WebGL stress
                           page...") from the collection run. Per-row
                           confirmation isn't possible - the generator
                           process's own stdout was never captured to a log
                           file, only the collector subprocess's was - so
                           this reflects the one run that was directly
                           observed, applied dataset-wide.

Usage:
  python add_mechanism_column.py ALL_MERGED_FINAL.csv ALL_MERGED_FINAL_V2.csv
"""

import sys
import pandas as pd

MECHANISM_MAP = {
    "cpu_intensive": "multiprocessing CPU busy-loop workers (float arithmetic, N = cores x intensity factor)",
    "memory_intensive": "bytearray allocate/mutate cycling, up to intensity% of available RAM",
    "disk_intensive": "repeated temp-file write+fsync+read+delete loop",
    "network_intensive": "loopback TCP socket streaming (127.0.0.1, client->server)",
    "bursty": "alternating cpu_intensive(high) bursts and idle sleep",
    "normal": "light sum-of-squares computation + sleep, scaled by intensity",
    "stress": "cpu_intensive + memory_intensive + disk_intensive + network_intensive run concurrently as 4 subprocesses",
    "gpu_intensive": "attempted torch/CUDA matmul -> WebGL shader page fallback -> CPU busy-loop last resort",
}

GPU_PATH_LABEL = "webgl_fallback"


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else "ALL_MERGED_FINAL.csv"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "ALL_MERGED_FINAL_V2.csv"

    df = pd.read_csv(in_path)
    n_before_cols = len(df.columns)

    unmapped = set(df["workload_type"].unique()) - set(MECHANISM_MAP)
    if unmapped:
        raise ValueError(f"workload_type values with no mechanism mapping: {unmapped}")

    df["generator_mechanism"] = df["workload_type"].map(MECHANISM_MAP)

    df["gpu_path"] = pd.NA
    gpu_mask = df["workload_type"] == "gpu_intensive"
    df.loc[gpu_mask, "gpu_path"] = GPU_PATH_LABEL

    df.to_csv(out_path, index=False)

    print(f"Loaded {len(df)} rows, {n_before_cols} columns from {in_path}")
    print(f"Added columns: generator_mechanism (all {len(df)} rows), "
          f"gpu_path ({gpu_mask.sum()} gpu_intensive rows, "
          f"{(~gpu_mask).sum()} other rows left blank)")
    print(f"Saved {out_path} ({len(df)} rows, {len(df.columns)} columns)")


if __name__ == "__main__":
    main()
