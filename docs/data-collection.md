# Data collection

## Collection code

All six people ran these shared scripts on their own machine. The seven resulting files were merged into one dataset: Samriddhi and Ujjwal on Mac; Arshita, Ashish, Avichal, Eshita and Ujjwal on Windows.

| Script in `src/collection/` | What it does |
|---|---|
| `hpe_workload_generators.py` | creates the 8 workload types at low, medium and high intensity |
| `hpe_collector.py` | samples the system every 0.5 s and processes every 5 s, including the Windows GPU |
| `hpe_run_experiment.py` | runs the full experiment (4 runs per type, 100 s each), checks each run and merges them |
| `hpe_run_gpu_only.py` | repeats only the GPU workload on Windows |
| `hpe_salvage_merge.py` | rebuilds the merged file if a session is interrupted |
| `merge_eshita_gpu_files.py` | replaces the first GPU rows from Eshita's laptop with the repeated ones |
| `merge_all_members_data.py` | merges the seven files; GPU stays empty on Mac rows |

```bash
python src/collection/hpe_run_experiment.py --runs-per-type 4 --duration 100 --interval 0.5 --process-interval 5
```

In the last version `stress` at high intensity runs each part at medium, and `cpu_intensive` at high uses 1.0× the cores instead of 1.5×, so that Windows laptops no longer miss samples. The example Mac run in `data/runs/` (5 September 2026, 28 runs, 5,600 samples) was recorded just before this change.

The submitted data documentation describes repeated runs across eight workloads on two machines. It reports 216 runs, with 28 runs each for seven workloads and 20 GPU-intensive runs; about 200 records per run; 42,923 records total; and 34,195 / 8,728 run-aware train/test rows. Consult the dataset report for the original run distribution and missingness discussion.

## Monitoring evidence

See [`monitoring/`](monitoring/) for the Grafana dashboards of the dataset and [`src/monitoring/`](../src/monitoring/) for the live one.

## Reproduction notes

The scripts were supplied from a team machine. Review their path and operating-system assumptions before running them. Record collector interval, process interval, duration, workload intensity, machine, run ID, and software versions for any new run. Do not merge a partial or failed collection into a final dataset without documenting the validation result.
