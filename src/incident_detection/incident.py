"""
Watches this machine and, when something looks wrong, writes an incident record (JSON)
that the planner can read later.

How it decides something is wrong (first version, kept simple on purpose):
  1. capture a baseline of 8 system metrics while the machine is quiet
  2. keep a rolling window of the last 3 seconds
  3. for every metric: z = (window mean - baseline mean) / baseline scale, increases only
  4. raise an incident when the largest z stays above Z_LIMIT for CONSECUTIVE samples in a row

The record says which metrics moved most, which processes are the likely cause (with their
parent and child pids), and a first guess at the kind of problem. The guess is a rule on
the top metric and is a placeholder for the trained fault-type model. confidence is left
empty until that exists.

Demo mode starts a fault from faults.py and checks that the monitor notices it. What was
injected is stored under the key _ground_truth. The planner must never read keys that start
with an underscore, otherwise the evaluation would be cheating.

usage:
    python3 incident.py --fault cpu_hog          # or memory_leak, disk_fill
    python3 incident.py --watch 30               # watch the quiet machine, no fault (false alarm check)
"""
import argparse
import json
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from collections import deque
from datetime import datetime

import psutil

HERE = os.path.dirname(os.path.abspath(__file__))
METRICS = ["cpu_percent", "memory_percent", "swap_percent", "disk_read_mbps",
           "disk_write_mbps", "net_rx_mbps", "net_tx_mbps", "load_1m"]
# smallest change we treat as one unit of "normal wobble", per metric
FLOOR = {"cpu_percent": 3.0, "memory_percent": 0.7, "swap_percent": 1.0, "disk_read_mbps": 1.0,
         "disk_write_mbps": 1.0, "net_rx_mbps": 0.05, "net_tx_mbps": 0.05, "load_1m": 0.3}
SAMPLE_EVERY = 0.5
WINDOW = 6          # samples, about 3 seconds
Z_LIMIT = 8.0
CONSECUTIVE = 3

GUESS = {"cpu_percent": "cpu_saturation", "load_1m": "cpu_saturation",
         "memory_percent": "memory_growth", "swap_percent": "memory_growth",
         "disk_read_mbps": "heavy_disk_io", "disk_write_mbps": "heavy_disk_io",
         "net_rx_mbps": "network_flood", "net_tx_mbps": "network_flood"}


class Sampler:
    def __init__(self):
        self.t = time.monotonic()
        self.disk = psutil.disk_io_counters()
        self.net = psutil.net_io_counters()
        psutil.cpu_percent(None)

    def read(self):
        now = time.monotonic()
        dt = max(now - self.t, 1e-3)
        disk, net = psutil.disk_io_counters(), psutil.net_io_counters()
        row = {
            "cpu_percent": psutil.cpu_percent(None),
            "memory_percent": psutil.virtual_memory().percent,
            "swap_percent": psutil.swap_memory().percent,
            "disk_read_mbps": (disk.read_bytes - self.disk.read_bytes) / dt / 1e6,
            "disk_write_mbps": (disk.write_bytes - self.disk.write_bytes) / dt / 1e6,
            "net_rx_mbps": (net.bytes_recv - self.net.bytes_recv) / dt / 1e6,
            "net_tx_mbps": (net.bytes_sent - self.net.bytes_sent) / dt / 1e6,
            "load_1m": os.getloadavg()[0],
        }
        self.t, self.disk, self.net = now, disk, net
        return row


def capture_baseline(seconds):
    s = Sampler()
    rows = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(SAMPLE_EVERY)
        rows.append(s.read())
    base = {}
    for m in METRICS:
        vals = [r[m] for r in rows]
        sd = statistics.pstdev(vals)
        base[m] = {"mean": statistics.fmean(vals), "std": sd, "scale": max(sd, FLOOR[m])}
    return base


def _short(cmd, n=110):
    cmd = " ".join(cmd) if isinstance(cmd, (list, tuple)) else (cmd or "")
    return cmd if len(cmd) <= n else cmd[: n - 3] + "..."


def snapshot_processes(interval=1.0, top=3):
    """top processes by cpu and by memory, measured over `interval` seconds"""
    me = os.getpid()
    procs = []
    for p in psutil.process_iter(["pid", "ppid", "name", "cmdline", "create_time", "memory_info"]):
        try:
            if p.info["pid"] == me or p.info["ppid"] == me:
                continue
            p.cpu_percent(None)
            procs.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    time.sleep(interval)
    now = time.time()
    rows = []
    for p in procs:
        try:
            info = p.info
            mem = info["memory_info"]
            try:
                kids = [c.pid for c in p.children(recursive=True)][:20]
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                kids = []
            parent_cmd = None
            try:
                par = psutil.Process(info["ppid"])
                parent_cmd = _short(par.cmdline() or par.name(), 80)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            rows.append({
                "pid": info["pid"], "ppid": info["ppid"], "name": info["name"],
                "cmd": _short(info["cmdline"] or info["name"]),
                "cpu_percent": round(p.cpu_percent(None), 1),
                "rss_mb": round((mem.rss if mem else 0) / 2**20, 1),
                "age_s": round(now - info["create_time"], 1),
                "parent_cmd": parent_cmd, "child_pids": kids,
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return {"by_cpu": sorted(rows, key=lambda r: -r["cpu_percent"])[:top],
            "by_memory": sorted(rows, key=lambda r: -r["rss_mb"])[:top]}


def build_incident(base, means, z):
    ranked = sorted(METRICS, key=lambda m: -z[m])
    top = [m for m in ranked[:3] if z[m] > 0]
    return {
        "incident_id": f"inc-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}",
        "detected_at": datetime.now().isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "platform": f"{platform.system()} {platform.release()}",
        "window_seconds": WINDOW * SAMPLE_EVERY,
        "anomaly": {
            "score": round(max(z.values()), 1),
            "rule": f"largest z >= {Z_LIMIT} for {CONSECUTIVE} samples in a row",
            "top_metrics": [{"metric": m,
                             "baseline_mean": round(base[m]["mean"], 3),
                             "window_mean": round(means[m], 3),
                             "z": round(z[m], 1)} for m in top],
        },
        "diagnosis": {
            "label": GUESS[top[0]] if top else "unknown",
            "method": "rule_on_top_metric (placeholder for the trained fault-type model)",
            "confidence": None,
        },
        "suspects": snapshot_processes(),
    }


def monitor(base, max_wait):
    """returns (incident, seconds until detected) or (None, None)"""
    s = Sampler()
    window = deque(maxlen=WINDOW)
    over = 0
    t0 = time.monotonic()
    while time.monotonic() - t0 < max_wait:
        time.sleep(SAMPLE_EVERY)
        window.append(s.read())
        if len(window) < WINDOW:
            continue
        means = {m: statistics.fmean(r[m] for r in window) for m in METRICS}
        z = {m: (means[m] - base[m]["mean"]) / base[m]["scale"] for m in METRICS}
        over = over + 1 if max(z.values()) >= Z_LIMIT else 0
        if over >= CONSECUTIVE:
            return build_incident(base, means, z), time.monotonic() - t0
    return None, None


def stop_tree(pid):
    try:
        root = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    tree = root.children(recursive=True) + [root]
    for p in tree:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(tree, timeout=4)
    for p in alive:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--fault", choices=["cpu_hog", "memory_leak", "disk_fill"])
    g.add_argument("--watch", type=int, metavar="SECONDS", help="watch with no fault injected")
    ap.add_argument("--baseline", type=int, default=15, help="seconds of quiet baseline")
    ap.add_argument("--max-wait", type=int, default=60)
    a = ap.parse_args()

    print(f"capturing a {a.baseline}s baseline, please keep the machine quiet ...")
    base = capture_baseline(a.baseline)

    proc, job, started = None, uuid.uuid4().hex[:6], None
    try:
        if a.fault:
            env = dict(os.environ, HPE_FAULT_KIND=a.fault)
            proc = subprocess.Popen([sys.executable, os.path.join(HERE, "faults.py"), "--job", job,
                                     "--seconds", str(a.max_wait + 10)], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            started = time.monotonic()
            print(f"fault started (pid {proc.pid}), monitoring ...")
            incident, after = monitor(base, a.max_wait)
        else:
            print(f"watching for {a.watch}s with nothing injected ...")
            incident, after = monitor(base, a.watch)

        if incident is None:
            print("no incident raised")
            return
        if a.fault:
            incident["_ground_truth"] = {"fault_kind": a.fault, "fault_pid": proc.pid,
                                         "seconds_from_start_to_detection": round(time.monotonic() - started, 1)}
        out_dir = os.path.join(HERE, "incidents")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, incident["incident_id"] + ".json")
        with open(path, "w") as f:
            json.dump(incident, f, indent=2)
        print(json.dumps(incident, indent=2))
        print(f"\nsaved {path}")
    finally:
        if proc is not None:
            stop_tree(proc.pid)
            shutil.rmtree(os.path.join(tempfile.gettempdir(), f"hpe_demo_fault_{job}"), ignore_errors=True)


if __name__ == "__main__":
    main()
