"""Live readings with psutil (same counters as the Stage 1 collector), plus a stress level per resource on the
same 0..1 scale the optimiser uses (0 = healthy machine in the dataset, 1 = worst workload in the dataset)."""
import math
import time
from types import SimpleNamespace

import psutil

from . import optimiser

RESOURCES = ["cpu", "memory", "disk", "network"]


NO_DISK = SimpleNamespace(read_bytes=0, write_bytes=0)
NO_NET = SimpleNamespace(packets_sent=0, packets_recv=0, bytes_sent=0, bytes_recv=0)


def _counters():
    """psutil gives None on a machine that counts no disk or network traffic, such as some containers"""
    return psutil.disk_io_counters() or NO_DISK, psutil.net_io_counters() or NO_NET


def snapshot(interval=1.0):
    d0, n0 = _counters()
    cpu = psutil.cpu_percent(interval=interval)          # blocks for `interval`, giving rates below
    d1, n1 = _counters()
    vm = psutil.virtual_memory()
    mb = 1024 * 1024
    return {
        "timestamp": time.time(),
        "cpu_percent": cpu,
        "cpu_count": psutil.cpu_count(),
        "memory_percent": vm.percent,
        "memory_used_gb": round(vm.used / 1024 ** 3, 2),
        "swap_percent": psutil.swap_memory().percent,
        "disk_read_mbps": (d1.read_bytes - d0.read_bytes) / mb / interval,
        "disk_write_mbps": (d1.write_bytes - d0.write_bytes) / mb / interval,
        "network_packets_per_s": ((n1.packets_sent - n0.packets_sent) + (n1.packets_recv - n0.packets_recv)) / interval,
        "network_mbps": ((n1.bytes_sent - n0.bytes_sent) + (n1.bytes_recv - n0.bytes_recv)) / mb / interval,
        "load_avg_1m": psutil.getloadavg()[0],
        "process_count": len(psutil.pids()),
    }


def stress(snap):
    return scale(snap["cpu_percent"], snap["memory_percent"], snap["disk_read_mbps"] + snap["disk_write_mbps"],
                 snap["network_packets_per_s"])


def scale(cpu_percent, memory_percent, disk_mbps, packets_per_s):
    """scale readings with the healthy/worst levels the optimiser took from the V3 dataset"""
    _, meta = optimiser.load_scenarios()
    healthy, worst = meta["healthy"], meta["worst"]
    live = {"cpu": cpu_percent, "memory": memory_percent, "disk": disk_mbps,
            "network": math.log10(max(packets_per_s, 1.0))}
    out = {k: min(max((live[k] - healthy[k]) / max(worst[k] - healthy[k], 1e-9), 0.0), 1.0) for k in live}
    out["worst"] = max(out.values())
    out["worst_resource"] = max(live, key=lambda k: out[k])
    return out


def level(resource, stress):
    """the reading at which this resource has this stress: scale() backwards (%, %, MB/s, packets/s)"""
    _, meta = optimiser.load_scenarios()
    healthy, worst = meta["healthy"][resource], meta["worst"][resource]
    v = healthy + stress * (worst - healthy)
    return 10 ** v if resource == "network" else v


def top_processes(n=5):
    for p in psutil.process_iter(["cpu_percent"]):     # first reading; cpu_percent needs two
        pass
    time.sleep(0.5)
    procs = [p.info for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"])
             if p.info["name"] != "System Idle Process"]                          # Windows counts the unused CPU as a program
    return sorted(procs, key=lambda x: (x["cpu_percent"] or 0) + (x["memory_percent"] or 0), reverse=True)[:n]
