"""Send live workload telemetry from this machine to Grafana Cloud.

Reads the same psutil readings as the Stage 1 collector (hpe_collector.py) every few
seconds and pushes them to the Grafana Cloud Prometheus stack (loftycrane498) through
its Influx line-protocol endpoint. Each field shows up in Grafana as `wla_<field>`,
for example `wla_cpu_percent`, labelled with `host` and `workload`.

Setup (once):
  1. In Grafana Cloud, create an access policy token with the `metrics:write` scope.
  2. Put it in a .env file next to this script:   GRAFANA_METRICS_TOKEN=glc_...
     (or export GRAFANA_METRICS_TOKEN in the shell). Never commit that file.

Run:
  python telemetry_exporter.py                      # workload label "live", every 5 s
  python telemetry_exporter.py --workload cpu_intensive --interval 2
  python telemetry_exporter.py --once --dry-run     # print one sample, send nothing
"""

import argparse
import base64
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil

# Defaults point at the team's Grafana Cloud stack (loftycrane498); override both for another stack.
PUSH_URL = os.environ.get("GRAFANA_METRICS_URL", "https://influx-prod-43-prod-ap-south-1.grafana.net/api/v1/push/influx/write")
METRICS_USER = os.environ.get("GRAFANA_METRICS_USER", "3557618")  # Prometheus instance ID of the stack
MEASUREMENT = "wla"


def load_token():
    token = os.environ.get("GRAFANA_METRICS_TOKEN")
    env_file = Path(__file__).with_name(".env")
    if not token and env_file.exists():
        for line in env_file.read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "GRAFANA_METRICS_TOKEN":
                token = value.strip().strip('"').strip("'")
    return token


class Sampler:
    """Turns psutil counters into the collector's per-second rates."""

    def __init__(self):
        self.t = time.time()
        self.disk = psutil.disk_io_counters()
        self.net = psutil.net_io_counters()
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None, percpu=True)

    def sample(self):
        now = time.time()
        dt = max(now - self.t, 1e-6)
        disk, net = psutil.disk_io_counters(), psutil.net_io_counters()
        mem, swap = psutil.virtual_memory(), psutil.swap_memory()
        cores = psutil.cpu_percent(interval=None, percpu=True) or [0.0]
        mb = 1024 * 1024

        s = {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "cpu_core_avg": sum(cores) / len(cores),
            "cpu_core_max": max(cores),
            "load_avg_1m": psutil.getloadavg()[0],
            "memory_percent": mem.percent,
            "memory_used_mb": mem.used / mb,
            "memory_available_mb": mem.available / mb,
            "memory_cached_mb": getattr(mem, "cached", getattr(mem, "inactive", 0)) / mb,
            "swap_percent": swap.percent,
            "swap_used_mb": swap.used / mb,
            "disk_usage_percent": psutil.disk_usage("/").percent,
            "disk_read_mbps": (disk.read_bytes - self.disk.read_bytes) / mb / dt if disk and self.disk else 0.0,
            "disk_write_mbps": (disk.write_bytes - self.disk.write_bytes) / mb / dt if disk and self.disk else 0.0,
            "network_rx_mbps": (net.bytes_recv - self.net.bytes_recv) / mb / dt,
            "network_tx_mbps": (net.bytes_sent - self.net.bytes_sent) / mb / dt,
            "network_packets_sent_per_s": (net.packets_sent - self.net.packets_sent) / dt,
            "network_packets_recv_per_s": (net.packets_recv - self.net.packets_recv) / dt,
            "network_errors_total": float(net.errin + net.errout),
            "network_drops_total": float(net.dropin + net.dropout),
        }
        self.t, self.disk, self.net = now, disk, net
        return {k: round(max(v, 0.0), 3) for k, v in s.items()}


def tag(value):
    return str(value).replace(" ", "_").replace(",", "_").replace("=", "_")


def to_line(sample, host, workload):
    fields = ",".join(f"{k}={v}" for k, v in sample.items())
    return f"{MEASUREMENT},host={tag(host)},workload={tag(workload)} {fields} {time.time_ns()}"


def push(line, token):
    auth = base64.b64encode(f"{METRICS_USER}:{token}".encode()).decode()
    req = urllib.request.Request(PUSH_URL, data=line.encode(), method="POST",
                                 headers={"Authorization": f"Basic {auth}", "Content-Type": "text/plain"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between samples (default 5)")
    ap.add_argument("--workload", default="live", help="workload label, e.g. cpu_intensive (default live)")
    ap.add_argument("--host", default=socket.gethostname().split(".")[0], help="host label")
    ap.add_argument("--once", action="store_true", help="send one sample and stop")
    ap.add_argument("--dry-run", action="store_true", help="print samples, send nothing")
    args = ap.parse_args()

    token = load_token()
    if not token and not args.dry_run:
        sys.exit("No GRAFANA_METRICS_TOKEN found (env var or grafana/.env). See the setup notes at the top.")

    sampler = Sampler()
    print(f"Sending telemetry as host={args.host} workload={args.workload} every {args.interval:g}s. Ctrl+C to stop.")
    while True:
        time.sleep(args.interval)
        line = to_line(sampler.sample(), args.host, args.workload)
        if args.dry_run:
            print(line)
        else:
            try:
                push(line, token)
            except urllib.error.HTTPError as e:
                print(f"push failed: HTTP {e.code} {e.read()[:200].decode(errors='replace')}", file=sys.stderr)
                if e.code in (401, 403):
                    sys.exit("Token rejected. Check it has the metrics:write scope.")
            except urllib.error.URLError as e:
                print(f"push failed: {e.reason}", file=sys.stderr)
        if args.once:
            break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
