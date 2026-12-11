# Data collection and monitoring

## Collection code

- `src/collection/hpe_workload_generators.py` — synthetic/controlled workload generators.
- `src/collection/hpe_collector.py` — system and process telemetry collector.
- `src/collection/hpe_run_experiment.py` — experiment orchestration, per-run validation, and merge workflow.

The submitted data documentation describes repeated runs across eight workloads on two machines. It reports 216 runs, with 28 runs each for seven workloads and 20 GPU-intensive runs; about 200 records per run; 42,923 records total; and 34,195 / 8,728 run-aware train/test rows. Consult the dataset report for the original run distribution and missingness discussion.

## Monitoring evidence

The team reports using Grafana for system-metric visualization. No dashboard export or screenshot was included in the supplied folder, so the dashboard panels, data source, and individual setup contributions still need evidence. Add approved screenshots or dashboard JSON under `assets/grafana/` and document what each panel shows.

## Reproduction notes

The scripts were supplied from a team machine. Review their path and operating-system assumptions before running them. Record collector interval, process interval, duration, workload intensity, machine, run ID, and software versions for any new run. Do not merge a partial or failed collection into a final dataset without documenting the validation result.
