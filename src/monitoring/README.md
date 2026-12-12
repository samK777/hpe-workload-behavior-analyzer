# Grafana – live workload telemetry

Part of the team's Grafana work (Eshita and Ujjwal). Eshita's dashboards (in [`docs/monitoring/`](../../docs/monitoring/)) chart the **collected dataset** (`ALL_MERGED_PREPROCESSED_V3.csv`, all members' Mac and Windows runs). This folder adds the **live** side: the same telemetry streamed from a running machine into Grafana Cloud, which is what the optimisation agent will watch.

All numbers below are real measurements from one run on 11 Dec 2026, 16:38–16:53 IST, on an Apple M4 MacBook Air (10 cores, 16 GB RAM). Nothing is simulated.

## How it works

```
psutil readings ──> telemetry_exporter.py ──> Grafana Cloud metrics ──> "Workload Telemetry" dashboard
 (every 2 s)         tags host + workload      (Prometheus / Mimir)      (Workload Analyser folder)
```

1. **Read** – `telemetry_exporter.py` takes the same system readings as the Stage 1 collector (`hpe_collector.py`): CPU, per-core CPU, load average, memory, swap, disk read/write, disk space, network traffic, packets, errors and drops. Disk and network counters are turned into per-second rates, as in the collector.
2. **Tag** – each sample carries two labels: `host` (machine name) and `workload` (which test was running).
3. **Send** – the sample is posted to Grafana Cloud's metrics endpoint. Each reading becomes a metric named `wla_<field>`, e.g. `wla_cpu_percent`.
4. **Show** – the dashboard (`workload_telemetry_dashboard.json`) queries those metrics. Host and Workload filters at the top narrow every panel.

## The demo run

`run_demo.py` ran the team's own generators (`hpe_workload_generators.py`, medium intensity) one at a time, with a short idle gap between each so the system settles and every change is easy to spot:

idle 60 s → cpu_intensive 2 min → idle → memory_intensive 2 min → idle → disk_intensive 2 min → idle → network_intensive 2 min → idle → stress 2 min → idle 60 s (idle gaps 30 s)

What was measured in each phase:

| Phase | Avg CPU | Peak load (1 min) | Avg memory | Peak disk write | Peak network receive |
|---|---|---|---|---|---|
| idle (all gaps) | 19% | – | 73% | 59 MB/s | 3 MB/s |
| cpu_intensive | 100% | 21.8 | 75% | 15 MB/s | 1 MB/s |
| memory_intensive | 20% | 13.0 * | 78% | 11 MB/s | 0.2 MB/s |
| disk_intensive | 19% | 3.8 | 72% | 2,520 MB/s | 2 MB/s |
| network_intensive | 15% | 2.8 | 72% | 3 MB/s | 163 MB/s |
| stress (all four together) | 100% | 20.4 | 75% | 3,097 MB/s | 149 MB/s |

\* Load average is a 1-minute moving figure, so it was still falling from the CPU phase when the memory phase began.

No network errors or dropped packets in any phase.

## Screenshots

| File | What it shows | How to read it |
|---|---|---|
| `screenshots/01_full_dashboard.png` | The whole dashboard for the 15-minute run | Top row: values at the end of the window (the final idle period). Below: every chart over the run. |
| `screenshots/02_workload_timeline.png` | Which test ran when | One bar per phase. Use it to line up the other charts. |
| `screenshots/03_cpu_usage.png` | Total CPU (green) and the busiest core (yellow) | Both hit 100% only in cpu_intensive and stress; the rest of the time the busiest core sits well above the total, i.e. load is uneven across cores. |
| `screenshots/04_disk_read_write.png` | Disk throughput | Reads above zero, writes below. Writes jump to 2–3 GB/s in disk_intensive and stress; reads stay near zero because macOS serves the re-read files from its cache. |
| `screenshots/05_network_receive_send.png` | Network throughput | Receive above zero, send below. About 150–160 MB/s each way in network_intensive and stress. |

## Dashboard panels

- **Right now** – CPU, memory and swap gauges; disk and network throughput; seconds since the last sample (red means the exporter has stopped).
- **Workload running** – timeline of the `workload` label.
- **CPU** – total and busiest-core CPU; 1-minute load average (above 10, the core count, means work is queueing).
- **Memory** – memory and swap %; used, available, cached and swap in MB.
- **Disk** – read/write throughput; space used on `/`.
- **Network** – receive/send throughput; packets per second; new errors and drops per minute.

## Limits, stated plainly

- **Memory test barely shows.** Average memory rose only from 73% to 78%. macOS compresses idle memory, so most of what the generator allocates never appears as "used". On Windows the same test shows a much larger rise (see Eshita's dataset dashboards).
- **Network traffic is loopback.** The generator talks to itself on 127.0.0.1, so it loads the network stack but not a real network card.
- **One machine, one run.** This proves the live pipeline; the dataset dashboards cover the full multi-machine experiment.
- **CPU frequency is not sent.** psutil reports a wrong value for it on Apple chips.

## Run it yourself

1. In Grafana Cloud, create an access policy token with only the `metrics:write` scope.
2. Put it in a `.env` file next to `telemetry_exporter.py`: `GRAFANA_METRICS_TOKEN=glc_...` (never commit this file). For a different Grafana stack, also set `GRAFANA_METRICS_URL` and `GRAFANA_METRICS_USER`.
3. Import `workload_telemetry_dashboard.json` into Grafana (Dashboards → New → Import).
4. Stream live readings, or replay the demo:

```bash
python telemetry_exporter.py --workload live        # Ctrl+C to stop
python run_demo.py                                   # about 14 minutes
python telemetry_exporter.py --once --dry-run       # print one sample, send nothing
```

Needs only `psutil` (already used by the collector).
