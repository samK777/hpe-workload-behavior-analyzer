"""Runs one of the team's workloads (hpe_workload_generators.py) inside an agent-owned container until it is stopped.

The agent can change two things while it runs, by writing a number to a file:
  /tmp/hpe/workers    how many worker processes run (cpu, bursty, disk)
  /tmp/hpe/memory_mb  how much memory the memory workload may hold; it gives the rest back, as a well-behaved program would
Two workloads are not the generator's own code, for the same reasons as in the fault test: network, because the team's generator
only talks to itself and that traffic never leaves the container, and memory, because the generator cannot give memory back."""
import multiprocessing
import os
import random
import socket
import sys
import time
from pathlib import Path

import hpe_workload_generators as gen

CTL = Path("/tmp/hpe")
FOREVER = 10 ** 9
BLOCK_MB = 25


def setting(name, default):
    try:
        return int((CTL / name).read_text())
    except (OSError, ValueError):
        return default


def cpu(_):
    gen._cpu_burn(time.monotonic() + FOREVER)


def bursty(intensity):
    busy, idle = {"low": (2, 8), "medium": (5, 5), "high": (8, 2)}[intensity]       # the generator's own times
    while True:
        t = time.time() % (busy + idle)                                             # all workers burst together
        if t < busy:
            gen._cpu_burn(time.monotonic() + busy - t)
        else:
            time.sleep(busy + idle - t)


def disk(intensity):
    gen.disk_intensive(FOREVER, intensity)


def memory(megabytes):
    blocks = []
    while True:
        want = max(setting("memory_mb", megabytes), BLOCK_MB) // BLOCK_MB
        if len(blocks) < want:
            blocks.append(bytearray(os.urandom(4096) * (256 * BLOCK_MB)))
        elif len(blocks) > want:
            del blocks[want:]
        else:
            b = random.choice(blocks)
            for i in range(0, len(b), 4096):
                b[i] = (b[i] + 1) % 256
            time.sleep(0.05)


def network(intensity):
    pause = {"low": 0.01, "medium": 0.002, "high": 0.0005}[intensity]
    gateway = next(".".join(str(int(g[i:i + 2], 16)) for i in (6, 4, 2, 0))
                   for _, dest, g, *_ in map(str.split, open("/proc/net/route").readlines()[1:]) if dest == "00000000")
    s, data = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), os.urandom(1400)
    while True:
        for _ in range(50):
            try:
                s.sendto(data, (gateway, 9))                                        # port 9 = discard
            except OSError:
                pass
        time.sleep(pause)


def normal(intensity):
    gen.normal(FOREVER, intensity)


POOLS = {"cpu": cpu, "bursty": bursty, "disk": disk}       # kinds whose number of workers can change


def main():
    kind, intensity, megabytes = sys.argv[1], sys.argv[2], int(sys.argv[3])
    CTL.mkdir(parents=True, exist_ok=True)
    start = lambda f, a: (p := multiprocessing.Process(target=f, args=(a,), daemon=True), p.start())[0]  # noqa: E731
    if kind == "stress":                                    # as in the generator: cpu, memory, disk and network together
        fixed = [start(memory, megabytes), start(disk, intensity), start(network, intensity)]
        pool, workers = cpu, max(1, (os.cpu_count() or 2) // 2)
    elif kind in POOLS:
        fixed, pool = [], POOLS[kind]
        workers = 1 if kind == "disk" else max(1, round((os.cpu_count() or 2) * (0.5 if intensity == "low" and kind == "cpu" else 1)))
    else:
        fixed, pool, workers = [start({"memory": memory, "network": network, "normal": normal}[kind],
                                      megabytes if kind == "memory" else intensity)], None, 0
    if pool and not (CTL / "workers").exists():
        (CTL / "workers").write_text(str(workers))
    running = []
    while all(p.is_alive() for p in fixed):
        want = setting("workers", workers) if pool else 0
        while len(running) < want:
            running.append(start(pool, intensity))
        while len(running) > want:
            running.pop().terminate()
        running = [p for p in running if p.is_alive()]
        time.sleep(0.5)
    sys.exit(1)


if __name__ == "__main__":
    main()
