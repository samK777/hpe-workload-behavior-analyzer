# Datasets

| File | Rows × columns | What it is |
|---|---|---|
| [`processed/ALL_MERGED_PREPROCESSED_V3.csv`](processed/ALL_MERGED_PREPROCESSED_V3.csv) | 42,923 × 122 | **the main dataset**: every model and report uses it |
| [`merged_system_metrics.csv`](merged_system_metrics.csv) | 2,700 × 29 | first collection, 23 August 2026: the whole machine |
| [`merged_process_metrics.csv`](merged_process_metrics.csv) | 170,634 × 12 | the same collection, per program |
| [`runs/`](runs/) | 28 runs, 5,600 samples | one full collection run from a Mac, 5 September 2026 |

## Main dataset
Collected by all six people on their own laptops with the same scripts (see [data collection](../docs/data-collection.md)), then cleaned and extended (see [preprocessing](../docs/preprocessing/README.md)).

| Property | Value |
|---|---|
| Runs | 216, about 200 readings each, one every 0.5 s |
| Workloads | normal, CPU, memory, disk, network, bursty and stress (28 runs each), GPU (20 runs) |
| Computers | Windows 31,731 rows, Mac 11,192 rows |
| Train / test | 34,195 / 8,728 rows, with whole runs kept on one side |
| Columns | raw readings, features over time (average, spread, change, range), scaled copies (`*_scaled`), and labels |

GPU readings are empty where the machine has none. They are never filled with 0, because that would look like an idle GPU.

## First collection
Used for the first dashboards and the first look at the data. It has nine workloads with 300 readings each, including gaming and mixed, which the main dataset does not have.

| Workload | System rows | Program rows |
|---|---:|---:|
| stress | 300 | 26,434 |
| memory_intensive | 300 | 24,634 |
| disk_intensive | 300 | 24,526 |
| mixed | 300 | 21,373 |
| network_intensive | 300 | 17,174 |
| cpu_intensive | 300 | 17,164 |
| bursty | 300 | 14,503 |
| normal | 300 | 14,092 |
| gaming | 300 | 10,734 |

There are no missing values or duplicate rows in the system file. In the program file, 271 program names are missing.

**What it taught the team:** one reading is not enough to recognise a load. CPU-intensive runs averaged only 23.5% CPU, while gaming and bursty runs were above 84%. That is why the main dataset describes how each reading moves over time.
