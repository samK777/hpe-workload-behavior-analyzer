"""
Fault injectors for the remediation demo.

Each fault runs as its own OS process, so a later fix (stopping or limiting that process)
has something real to act on. Every fault has a hard time limit and cleans up after itself,
also when it is stopped with SIGTERM.

Normally started by incident.py. By hand:
    HPE_FAULT_KIND=cpu_hog python3 faults.py --job demo1 --seconds 40

kinds: cpu_hog, memory_leak, disk_fill

The kind is passed through the environment on purpose, so the command line of the process
does not spell out which kind of fault it is.
"""
import argparse
import multiprocessing
import os
import shutil
import signal
import sys
import tempfile
import time

import psutil

STOP = False


def _on_term(signum, frame):
    global STOP
    STOP = True


def _burn(deadline):
    x = 0.0001
    while time.monotonic() < deadline:
        x = (x * 1.000001 + 3.14159) % 99999.0


def cpu_hog(seconds, workers, **_):
    deadline = time.monotonic() + seconds
    procs = [multiprocessing.Process(target=_burn, args=(deadline,), daemon=True) for _ in range(workers)]
    for p in procs:
        p.start()
    try:
        while not STOP and time.monotonic() < deadline:
            time.sleep(0.2)
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()


def memory_leak(seconds, mb, **_):
    # grows by 40 MB every half second until the cap, then holds until the time limit
    deadline = time.monotonic() + seconds
    blocks = []
    step = 40 * 1024 * 1024
    held = 0
    try:
        while not STOP and time.monotonic() < deadline:
            if held < mb * 1024 * 1024:
                b = bytearray(step)
                for i in range(0, step, 4096):   # touch every page so it really counts
                    b[i] = 1
                blocks.append(b)
                held += step
            time.sleep(0.5)
    finally:
        blocks.clear()


def disk_fill(seconds, mb, job, **_):
    # writes 20 MB every half second (about 40 MB/s) into a private temp folder
    folder = os.path.join(tempfile.gettempdir(), f"hpe_demo_fault_{job}")
    os.makedirs(folder, exist_ok=True)
    chunk = os.urandom(20 * 1024 * 1024)
    deadline = time.monotonic() + seconds
    written, i = 0, 0
    try:
        while not STOP and time.monotonic() < deadline:
            if written < mb * 1024 * 1024:
                with open(os.path.join(folder, f"f{i}.bin"), "wb") as f:
                    f.write(chunk)
                    f.flush()
                    os.fsync(f.fileno())
                written += len(chunk)
                i += 1
            time.sleep(0.5)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


KINDS = {"cpu_hog": cpu_hog, "memory_leak": memory_leak, "disk_fill": disk_fill}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--seconds", type=int, default=40, help="hard time limit")
    ap.add_argument("--mb", type=int, default=None, help="size cap for memory_leak / disk_fill")
    ap.add_argument("--workers", type=int, default=None, help="cpu_hog worker processes")
    a = ap.parse_args()

    kind = os.environ.get("HPE_FAULT_KIND")
    if kind not in KINDS:
        sys.exit(f"HPE_FAULT_KIND must be one of {list(KINDS)}")

    total_mb = psutil.virtual_memory().total // 2**20
    mb = a.mb if a.mb else (min(int(total_mb * 0.12), 2000) if kind == "memory_leak" else 800)
    workers = a.workers or max(2, (os.cpu_count() or 4) // 2)

    signal.signal(signal.SIGTERM, _on_term)
    signal.signal(signal.SIGINT, _on_term)
    KINDS[kind](seconds=a.seconds, workers=workers, mb=mb, job=a.job)


if __name__ == "__main__":
    main()
