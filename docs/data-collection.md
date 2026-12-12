# Data collection

## Collection code

- `src/collection/hpe_workload_generators.py` — synthetic/controlled workload generators.
- `src/collection/hpe_collector.py` — system and process telemetry collector.
- `src/collection/hpe_run_experiment.py` — experiment orchestration, per-run validation, and merge workflow.
- `src/collection/merge_all_members_data.py` and the other scripts there — merging and repairing runs.
- `data/runs/` — one example run from a Mac.

The submitted data documentation describes repeated runs across eight workloads on two machines. It reports 216 runs, with 28 runs each for seven workloads and 20 GPU-intensive runs; about 200 records per run; 42,923 records total; and 34,195 / 8,728 run-aware train/test rows. Consult the dataset report for the original run distribution and missingness discussion.

## Monitoring evidence

See [`monitoring/`](monitoring/) for the Grafana dashboards of the dataset and [`src/monitoring/`](../src/monitoring/) for the live one.

## Reproduction notes

The scripts were supplied from a team machine. Review their path and operating-system assumptions before running them. Record collector interval, process interval, duration, workload intensity, machine, run ID, and software versions for any new run. Do not merge a partial or failed collection into a final dataset without documenting the validation result.
