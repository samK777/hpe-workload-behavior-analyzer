# Runs the team's workload generators one after another while the exporter streams telemetry,
# tagging every sample with the workload that was running. Takes about 14 minutes.
import multiprocessing as mp
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "01-data-collection-common"))
import hpe_workload_generators as g  # noqa: E402

EXPORTER = HERE / "telemetry_exporter.py"
PHASES = [("idle", None, 60), ("cpu_intensive", g.cpu_intensive, 120), ("idle", None, 30),
          ("memory_intensive", g.memory_intensive, 120), ("idle", None, 30),
          ("disk_intensive", g.disk_intensive, 120), ("idle", None, 30),
          ("network_intensive", g.network_intensive, 120), ("idle", None, 30),
          ("stress", g.stress, 120), ("idle", None, 60)]

if __name__ == "__main__":
    for label, fn, seconds in PHASES:
        exporter = subprocess.Popen([sys.executable, str(EXPORTER), "--workload", label, "--interval", "2"])
        print(time.strftime("%H:%M:%S"), "start", label, f"{seconds}s", flush=True)
        if fn:
            p = mp.Process(target=fn, args=(seconds,), kwargs={"intensity": "medium"})
            p.start()
            p.join()
        else:
            time.sleep(seconds)
        exporter.terminate()
        exporter.wait()
    print(time.strftime("%H:%M:%S"), "done", flush=True)
