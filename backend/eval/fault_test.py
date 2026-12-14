"""Labelled fault test: real accuracy for the anomaly detectors and the workload classifier.

For each fault: quiet period (label 0) -> the team's own generator (hpe_workload_generators.py, label 1)
-> recovery (label 0). Readings come from the team collector every 1.0 s, as in the training runs.
Nothing is trained and the V3 dataset is not touched: the saved models only make predictions.

  collect:  python eval/fault_test.py run              (about 65 min, writes eval/results/run_<os>_<time>.csv)
            python eval/fault_test.py run --quick      (about 2 min, to check it works)
  score:    python eval/fault_test.py score FILE [FILE ...]   (Mac and Windows files can be scored together)
  upload:   python eval/fault_test.py upload FILE [FILE ...]  (Windows runner does this by itself)
Readings are written as they are taken: a crash or Ctrl+C keeps everything so far (file ends in _partial).

The network fault is real traffic from another machine (a public speed-test server), not the team's generator: that one
stays inside the laptop, and Windows does not count such traffic. It uses up to about 840 MB in a full run, and is skipped
on a metered connection or without internet.

Works on macOS, Windows and Linux. Close heavy apps first: anything else that loads the machine during a
quiet period counts against the detectors as a false alarm.
"""
import argparse
import json
import multiprocessing
import os
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

if any(c in sys.argv for c in ("run", "check-load")):
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")     # a load starts many processes; numpy should not reserve memory for threads in each

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core import hpe_collector, hpe_workload_generators as gen   # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
FAULTS = ["cpu_intensive", "memory_intensive", "disk_intensive", "network_intensive", "bursty", "stress"]
TRANSITION_S = 5          # rolling window length: the first 5 s after a change mix both sides


MACHINE = {"Windows": "WIN", "Darwin": "MAC"}.get(platform.system(), platform.system().upper())

# Upload (Windows runs only): Supabase Storage, bucket fault-test-results, folder windows/.
# The publishable key is public by design; the bucket only lets it ADD new files (no read, overwrite or delete).
SUPABASE_URL = os.getenv("FAULT_TEST_SUPABASE_URL") or "https://xvuuvcsbneejvnxpqqpt.supabase.co"   # another address only for the automatic checks
PUBLISHABLE_KEY = "sb_publishable_Ip0G7vLxLkozTa20xxMwtA_HMqMJgqw"
BUCKET = "fault-test-results"
SHORT = os.getenv("FAULT_TEST_SHORT") == "1"     # checks the whole script in minutes: all steps, short times, nothing sent to the real Supabase

# Network fault: paced downloads from Cloudflare's public speed-test server. Nothing about the laptop is sent.
NET_HOST = "speed.cloudflare.com"
NET_MB_PER_S = {"low": 1.0, "medium": 2.0, "high": 5.0}
NET_PIECE = 25_000_000                     # bytes per request (the server refuses much larger ones)
NET_MIN_SHARE = 0.25                       # below this share of the planned speed the step is not a real network load


def _open_piece(size):
    import http.client
    c = http.client.HTTPSConnection(NET_HOST, timeout=10)
    c.request("GET", f"/__down?bytes={size}", headers={"User-Agent": "fault-test"})
    r = c.getresponse()
    if r.status != 200:
        c.close()
        raise RuntimeError(f"the speed-test server refused (code {r.status})")
    return c, r


def network_intensive_real(duration, intensity="medium"):
    """download at a steady, limited speed for `duration` seconds"""
    rate = NET_MB_PER_S[intensity] * 1e6
    start, got, fails, conn, resp, last = time.monotonic(), 0, 0, None, None, None
    while (t := time.monotonic() - start) < duration:
        if got > rate * t:                                             # ahead of the planned speed: wait
            time.sleep(min((got - rate * t) / rate, 0.2))
            continue
        try:
            if resp is None:
                conn, resp = _open_piece(NET_PIECE)
            data = resp.read(64 * 1024)
            if data:
                got += len(data)
                continue
            conn.close()
            resp = None                                                # piece finished, ask for the next one
        except (OSError, RuntimeError) as e:
            resp, last, fails = None, e, fails + 1
            if fails >= 8:
                break
            time.sleep(min(2.0, max(0.0, duration - (time.monotonic() - start))))
    if conn is not None:
        conn.close()
    if got < NET_MIN_SHARE * rate * duration:
        reason = f": {last}" if last else ""
        raise RuntimeError(f"too little network traffic ({got / 1e6:.0f} of {rate * duration / 1e6:.0f} MB planned){reason}")


def _network_ready():
    """raises a plain reason if the network fault should not run here; checked before the step, so no time is wasted"""
    if platform.system() == "Windows":
        import subprocess
        ps = ("[void][Windows.Networking.Connectivity.NetworkInformation,Windows,ContentType=WindowsRuntime];"
              "[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()"
              ".GetConnectionCost().NetworkCostType")
        try:
            cost = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                                  timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            cost = ""
        if cost in ("Fixed", "Variable"):
            raise RuntimeError("the connection is metered, so the large download was not started")
    try:
        c, r = _open_piece(1000)
        r.read()
        c.close()
    except OSError:
        raise RuntimeError("no internet connection to the speed-test server") from None


def _why(e):
    """plain reason for a failed step"""
    import errno
    if isinstance(e, MemoryError):
        return "not enough free memory"
    if isinstance(e, PermissionError):
        return "no permission (antivirus or a protected folder blocked it)"
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return "disk is full"
    if isinstance(e, ConnectionError) or "socket" in repr(e).lower():
        return "local network test was blocked (firewall)"
    return str(e) if isinstance(e, RuntimeError) else repr(e)


PART_FAILED = {41: "not enough free memory", 42: "disk is full"}     # exit codes of a part, see _Part


class _Part(multiprocessing.Process):
    """One process started by a team generator. The generators do not look at how their processes end, so a stress step
    could lose its memory or disk load and still count as done; this remembers every process so that can be checked."""
    started = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.part = kwargs["target"].__name__.strip("_")
        _Part.started.append(self)

    def run(self):
        import errno
        _watch_parts()
        try:
            super().run()
            _check_parts()
        except MemoryError:
            sys.exit(41)
        except OSError as e:
            sys.exit(42 if e.errno == errno.ENOSPC else 43)
        except _PartStopped as e:
            sys.exit(e.code)


class _PartStopped(RuntimeError):
    def __init__(self, part, code):
        super().__init__(f"the {part} part stopped early: {PART_FAILED.get(code, f'exit code {code}')}")
        self.code = code


def _watch_parts():
    from types import SimpleNamespace
    _Part.started = []
    gen.multiprocessing = SimpleNamespace(Process=_Part)


def _check_parts():
    for p in _Part.started:
        if p.exitcode:
            raise _PartStopped(p.part, p.exitcode)


def _run_generator(name, duration, intensity, reason_file):
    """runs one generator in its own process (the team's, or the real download for the network fault); if it or any
    process it started fails, writes the plain reason for the parent"""
    try:
        _watch_parts()
        (network_intensive_real if name == "network_intensive" else getattr(gen, name))(duration, intensity=intensity)
        _check_parts()
    except BaseException as e:                                          # noqa: BLE001 - reported, then exit 3
        try:
            Path(reason_file).write_text(_why(e), encoding="utf-8")
        finally:
            sys.exit(3)


def _remove_leftovers():
    """a disk load that was cut off leaves its last file behind (up to 100 MB)"""
    import tempfile
    for f in Path(tempfile.gettempdir()).glob("hpe_disk_stress_*.tmp"):
        try:
            f.unlink()
        except OSError:
            pass


def check_load(seconds=20):
    """before the long test: a short try of the heaviest step. True when every part of it kept running"""
    RESULTS.mkdir(parents=True, exist_ok=True)
    reason = RESULTS / "load_check.txt"
    reason.unlink(missing_ok=True)
    p = multiprocessing.Process(target=_run_generator, args=("stress", seconds, "medium", str(reason)))
    p.start()
    p.join()
    if p.exitcode:
        print(f"load check failed: {reason.read_text(encoding='utf-8') if reason.exists() else f'exit code {p.exitcode}'}", flush=True)
    reason.unlink(missing_ok=True)
    _remove_leftovers()
    return not p.exitcode


def _plan(quick):
    """Round 1: every fault at medium, plus a 'normal' control (light everyday load, should NOT be flagged).
    Round 2: every fault again at high, in reverse order, so each fault is measured twice and order effects cancel.
    The team's generators define low/medium/high exactly as in the training runs."""
    quiet, active, recover = (8, 10, 4) if quick else (120, 120, 60)
    if SHORT:
        quiet, active, recover = 12, 20, 6
    faults = FAULTS[:2] if quick else FAULTS
    r1 = [(f, "medium", 1) for f in faults] + [("normal", "medium", 0)]
    r2 = [(f, "high", 1) for f in reversed(faults)]
    return [(1, *x) for x in r1] + [(2, *x) for x in r2], (quiet, active, recover)


def _machine_info():
    """facts about the machine that help explain the results; no names, users or addresses"""
    import psutil
    vm = psutil.virtual_memory()
    procs = list(psutil.process_iter(["name"]))
    for p in procs:                                   # first cpu_percent call only primes the counter
        try:
            p.cpu_percent(None)
        except (psutil.Error, OSError):
            pass
    time.sleep(1.0)
    busy = []
    for p in procs:
        try:
            busy.append((p.cpu_percent(None), p.info["name"]))
        except (psutil.Error, OSError):
            pass
    busy.sort(reverse=True)
    return {"os": platform.platform(), "machine": MACHINE, "python": platform.python_version(),
            "cpu_cores_logical": psutil.cpu_count(), "cpu_cores_physical": psutil.cpu_count(logical=False),
            "ram_gb": round(vm.total / 2**30, 1), "ram_used_pct_at_start": vm.percent,
            "on_battery": (lambda b: None if b is None else not b.power_plugged)(psutil.sensors_battery())
            if hasattr(psutil, "sensors_battery") else None,
            "busiest_processes_at_start": [f"{n} ({c:.0f}%)" for c, n in busy[:5]]}


def _collect(quick, do_upload=False):
    """Writes every reading to disk as it is taken, so a crash, power cut or Ctrl+C keeps everything so far.
    Prints a checkpoint with the time left after every step, and saves progress to <run>_progress.json.
    A step that fails is logged and skipped; the test goes on with the next one.
    With do_upload, a copy is uploaded after each round, so even a laptop that dies later has sent its data."""
    import csv
    plan, (quiet, active, recover) = _plan(quick)
    step_s = quiet + active + recover
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"run_{MACHINE.lower()}_{datetime.now():%Y%m%d_%H%M%S}{'_quick' if quick else ''}.csv"
    progress_file = out.with_name(out.stem + "_progress.json")
    fh = open(out, "w", newline="", encoding="utf-8")
    state = {"writer": None, "n": 0, "errors": []}
    phase = {"label": 0, "phase": "warmup", "fault": None, "intensity": None, "round": 0, "attempt": "0",
             "changed_at": time.monotonic()}
    failed_attempts = []                    # rows of these attempts are dropped when scoring
    info = {**_machine_info(), "network_fault": f"real download from {NET_HOST}, MB/s {NET_MB_PER_S}"}

    class Sink:
        def writerow(self, row):
            row = {**row, "label": phase["label"], "phase": phase["phase"], "fault": phase["fault"],
                   "intensity": phase["intensity"], "round": phase["round"], "attempt": phase["attempt"],
                   "s_since_change": round(time.monotonic() - phase["changed_at"], 2), "machine": MACHINE}
            if platform.system() != "Windows":
                row["gpu_percent"] = ""                                 # NaN off Windows, same rule as preprocess.py
            if state["writer"] is None:
                state["writer"] = csv.DictWriter(fh, fieldnames=list(row), extrasaction="ignore")
                state["writer"].writeheader()
            state["writer"].writerow(row)
            fh.flush()
            state["n"] += 1

        def flush(self):
            pass

    col = hpe_collector.SystemCollector(output_file=None)
    col.writer = col.file = Sink()
    hpe_collector.psutil.cpu_percent(interval=None)
    hpe_collector.psutil.cpu_percent(interval=None, percpu=True)

    def sample_for(seconds):
        end = time.monotonic() + seconds
        nxt = time.monotonic()
        while time.monotonic() < end:
            nxt += 1.0
            try:
                col.collect("eval", "eval", "eval")
            except Exception as e:                                       # one bad reading never stops the test
                state["errors"].append(f"reading: {e!r}")
            time.sleep(max(nxt - time.monotonic(), 0))

    def set_phase(label, name, fault, intensity, rnd, attempt):
        phase.update(label=label, phase=name, fault=fault, intensity=intensity, round=rnd, attempt=attempt,
                     changed_at=time.monotonic())

    started = time.monotonic()
    done = []

    def checkpoint(i, note):
        elapsed = time.monotonic() - started
        left = (len(plan) - i) * step_s
        finish = datetime.fromtimestamp(time.time() + left)
        msg = (f"[checkpoint {i}/{len(plan)}] {note} | elapsed {int(elapsed // 60)} min {int(elapsed % 60)} s"
               f" | {'about ' + str(int(round(left / 60))) + ' min left' if left >= 60 else 'under 1 min left'}"
               f" (done ~{finish:%H:%M}) | {state['n']} readings saved")
        print(msg, flush=True)
        try:
            progress_file.write_text(json.dumps({"steps_done": i, "steps_total": len(plan), "readings": state["n"],
                                                 "minutes_left": round(left / 60, 1), "finish_about": f"{finish:%H:%M}",
                                                 "done": done, "errors": state["errors"][-20:], "machine_info": info},
                                                indent=1))
        except OSError:
            pass

    if platform.system() == "Windows":           # keep the laptop awake while this process runs (reverts on exit)
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    print(f"plan: {len(plan)} steps x {step_s // 60} min {step_s % 60} s = about {len(plan) * step_s // 60} min "
          f"(round 1 medium + normal control, round 2 high)", flush=True)
    if info["on_battery"]:
        print("note: running on battery - plug in if you can (battery saving changes the readings)", flush=True)
    p = None
    try:
        sample_for(5)                                                  # warm-up, dropped when scoring
        checkpoint(0, "started")
        for i, (rnd, f, intensity, label) in enumerate(plan, start=1):
            for attempt in (1, 2):                                     # a failed step is tried once more
                aid = f"{i}.{attempt}"
                try:
                    if f == "network_intensive":
                        _network_ready()
                    set_phase(0, "quiet", f, intensity, rnd, aid)
                    sample_for(quiet)
                    set_phase(label, "fault" if label else "control", f, intensity, rnd, aid)
                    if not hasattr(gen, f):
                        raise RuntimeError(f"no generator called {f}")
                    reason_file = out.with_name(f"{out.stem}_reason_{aid}.txt")
                    p = multiprocessing.Process(target=_run_generator, args=(f, active, intensity, str(reason_file)))
                    p.start()
                    sample_for(active)
                    p.join(timeout=30)
                    if p.is_alive():
                        p.terminate()
                        p.join(timeout=10)
                    code = p.exitcode
                    _remove_leftovers()
                    set_phase(0, "recovery", f, intensity, rnd, aid)
                    sample_for(recover)
                    if code not in (0, None, -15):                  # -15 = stopped by us after its time
                        why = reason_file.read_text(encoding="utf-8") if reason_file.exists() else f"exit code {code}"
                        reason_file.unlink(missing_ok=True)
                        raise RuntimeError(f"the {f} generator failed: {why}")
                    done.append(f"{f}/{intensity}")
                    checkpoint(i, f"round {rnd}: {f} ({intensity}) done" + (" on the 2nd try" if attempt == 2 else ""))
                    break
                except KeyboardInterrupt:
                    raise
                except Exception as e:
                    if p is not None and p.is_alive():
                        p.terminate()
                    failed_attempts.append(aid)
                    why = _why(e)
                    state["errors"].append(f"{f}/{intensity} try {attempt}: {why}")
                    if attempt == 1:
                        print(f"  {f} ({intensity}) failed: {why}. Cooling down 30 s, then trying once more.", flush=True)
                        set_phase(0, "cooldown", f, intensity, rnd, aid)
                        sample_for(30)
                    else:
                        checkpoint(i, f"round {rnd}: {f} ({intensity}) SKIPPED after 2 tries ({why}); going on")
            if do_upload and i < len(plan) and plan[i][0] != rnd:      # end of round 1: send a copy now
                fh.flush()
                snap = out.with_name(out.stem + f"_round{rnd}.csv")
                snap.write_bytes(out.read_bytes())
                upload(snap)
    except KeyboardInterrupt:
        print("stopped by Ctrl+C - keeping what was collected", flush=True)
    finally:
        if p is not None and p.is_alive():
            p.terminate()
        fh.close()
    complete = len(done) == len(plan)
    if not complete:
        out = out.rename(out.with_name(out.stem + "_partial.csv"))
    meta = out.with_name(out.stem + "_machine.json")
    meta.write_text(json.dumps({**info, "complete": complete, "done": done, "errors": state["errors"][:50],
                                "failed_attempts": failed_attempts,
                                "readings": state["n"], "plan_seconds": [quiet, active, recover]}, indent=1))
    print(f"saved {out} ({state['n']} readings; {len(done)} of {len(plan)} steps"
          + (f"; problems: {state['errors'][:3]}" if state["errors"] else "") + ")", flush=True)
    uploaded = []
    if do_upload:
        for f in (out, meta):
            name = upload(f)
            uploaded.append({"file": f.name, "stored_as": name})
    status = {"complete": complete, "readings": state["n"], "steps_done": len(done), "steps_total": len(plan),
              "csv": str(out), "errors": state["errors"][:10], "uploaded": uploaded,
              "all_uploaded": bool(uploaded) and all(u["stored_as"] for u in uploaded)}
    (RESULTS / "last_status.json").write_text(json.dumps(status, indent=1))
    return out


def upload(path, tries=6):
    """Adds one file to the bucket under windows/ with a unique name; retries with growing waits.
    Never overwrites. Returns the stored name, or None (the file always stays on this machine)."""
    import secrets
    import urllib.error
    import urllib.request
    path = Path(path)
    if SHORT and not os.getenv("FAULT_TEST_SUPABASE_URL"):
        print(f"short check: {path.name} not uploaded", flush=True)
        return "short-check"
    name = f"{'windows' if MACHINE == 'WIN' else MACHINE.lower()}/{datetime.now():%Y%m%d_%H%M%S}_{secrets.token_hex(4)}_{path.name}"
    data = path.read_bytes()
    ctype = {".html": "text/html", ".json": "application/json"}.get(path.suffix, "text/csv")
    for i in range(tries):
        req = urllib.request.Request(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{name}", data=data, method="POST",
                                     headers={"apikey": PUBLISHABLE_KEY, "Content-Type": ctype, "x-upsert": "false"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                if r.status in (200, 201):
                    print(f"uploaded {path.name} -> {BUCKET}/{name}", flush=True)
                    return name
        except urllib.error.HTTPError as e:
            msg = e.read()[:200]
            if e.code in (400, 401, 403, 409, 413):                     # will not fix itself by retrying
                print(f"upload refused ({e.code}: {msg!r}); file kept at {path}", flush=True)
                return None
            print(f"upload try {i + 1} failed ({e.code}); retrying", flush=True)
        except Exception as e:
            print(f"upload try {i + 1} failed ({e!r}); retrying", flush=True)
        if i + 1 < tries:
            time.sleep(min(5 * 2 ** i, 120))
    print(f"upload gave up after {tries} tries; file kept at {path}", flush=True)
    return None


def check_upload():
    """before the long test: sends one tiny file the same way the readings are sent. True when Supabase stored it"""
    RESULTS.mkdir(parents=True, exist_ok=True)
    f = RESULTS / "upload_check.json"
    f.write_text(json.dumps({"upload_check": True}))
    try:
        return upload(f, tries=4) is not None
    finally:
        f.unlink(missing_ok=True)


def fetch():
    """Mac side: download every Windows upload not yet here (needs SUPABASE_SERVICE_ROLE_KEY in backend/.env)."""
    import urllib.request
    from app import config
    if not config.SUPABASE_KEY:
        sys.exit("SUPABASE_SERVICE_ROLE_KEY missing in backend/.env")
    h = {"apikey": config.SUPABASE_KEY, "Authorization": f"Bearer {config.SUPABASE_KEY}"}
    req = urllib.request.Request(f"{SUPABASE_URL}/storage/v1/object/list/{BUCKET}", method="POST",
                                 data=json.dumps({"prefix": "windows/", "limit": 1000}).encode(),
                                 headers={**h, "Content-Type": "application/json"})
    items = json.load(urllib.request.urlopen(req, timeout=60))
    dest = RESULTS / "windows"
    dest.mkdir(parents=True, exist_ok=True)
    got = []
    for it in items:
        target = dest / it["name"]
        if not target.exists():
            r = urllib.request.Request(f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/windows/{it['name']}", headers=h)
            target.write_bytes(urllib.request.urlopen(r, timeout=120).read())
            got.append(target)
    print(f"{len(items)} uploads, {len(got)} new: {[g.name for g in got]}")
    return got


def _trained_on(raw):
    from app.services import windows_model
    return any(len(d) == len(raw) and np.allclose(d.cpu_percent, raw.cpu_percent) for d in windows_model.laptops().values())


def add(files):
    """adds finished Windows recordings to the Windows model's training data (readings only: no process names or times)"""
    from app.services import windows_model as wm
    wm.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    for f in files:
        raw = pd.read_csv(f, low_memory=False)
        if raw.machine.iloc[0] != "WIN" or _trained_on(raw):
            print(f"skipped {Path(f).name}: not a Windows run, or already added")
            continue
        target = wm.RUNS_DIR / f"windows_laptop_{len(wm.laptops()) + 1}.csv"
        raw[wm.LEVELS + wm.RATES + wm.KEEP].round(4).to_csv(target, index=False)
        print(f"{Path(f).name} -> {target.name} ({len(raw)} readings). Now run train_models.py and eval/check_best.py")


def _metrics(y, flag, score):
    from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score
    if len(y) == 0:                                                     # nothing to score in this group
        return {"precision": None, "recall": None, "f1": None, "roc_auc": None}
    return {"precision": round(precision_score(y, flag, zero_division=0), 3),
            "recall": round(recall_score(y, flag, zero_division=0), 3),
            "f1": round(f1_score(y, flag, zero_division=0), 3),
            "roc_auc": round(roc_auc_score(y, score), 3) if len(set(y)) > 1 else None}


def score(files):
    from app.services import diagnosis, features, windows_model
    if not diagnosis.ready():
        sys.exit("models missing: run train_models.py first")
    m, meta = diagnosis.load(), features.meta()
    parts = []
    for i, f in enumerate(files):
        raw = pd.read_csv(f, low_memory=False)
        raw["run"] = i
        side = Path(f).with_name(Path(f).stem + "_machine.json")
        if side.exists() and "attempt" in raw:                          # rows of failed attempts are not trusted
            bad = set(json.loads(side.read_text()).get("failed_attempts", []))
            raw = raw[~raw["attempt"].astype(str).isin(bad)].reset_index(drop=True)
        for c, default in [("intensity", "medium"), ("round", 1)]:      # files from the first version lack these
            if c not in raw:
                raw[c] = default
        X = features.build(raw, meta)                     # one continuous run, rolling features as live
        out = raw[["run", "machine", "phase", "fault", "intensity", "round", "label", "s_since_change"]].copy()
        out["iforest"] = -m["iso"].score_samples(X)
        out["iforest_flag"] = m["iso"].predict(X) == -1
        out["copod"] = m["copod"].decision_function(X)
        out["copod_flag"] = out["copod"] > m["copod"].threshold_
        if m["gmm"] is not None:
            out["gmm"] = -m["gmm"].score_samples(X[meta["gmm"]["features"]].values)
            out["gmm_flag"] = out["gmm"] > meta["gmm"]["threshold"]
        machine = str(raw["machine"].iloc[0])
        usual = windows_model.usual_level(raw)
        st, _, _ = diagnosis.stages(raw, X, machine, usual)                  # the backend's own code, not a copy
        if diagnosis.uses_windows_model(machine, usual) and _trained_on(raw):
            print(f"note: {Path(f).name} is one of the laptops the Windows model was trained on, so its score is too good; "
                  "eval/check_best.py scores it fairly", flush=True)
        votes = [c for c in ["by_windows_model", "by_cpu_stress"] if "by_windows_model" in st] or ["by_isolation_forest", "by_random_forest", "by_cpu_stress"]
        out["agent_flag"], out["agent"] = st.alarm.values, st[votes].sum(axis=1).values
        out["rf_says"], out["agent_says"] = st.rf_says.values, st.workload_type.values
        parts.append(out)
    d = pd.concat(parts, ignore_index=True)
    d = d[d.phase != "warmup"]
    steady = d[d.s_since_change >= TRANSITION_S]          # leave out the 5 s straight after each change
    detectors = [c for c in ["agent", "iforest", "copod", "gmm"] if c in d]

    report = {"files": [str(f) for f in files], "readings": int(len(d)), "steady_readings": int(len(steady)),
              "machines": sorted(d.machine.unique().tolist()), "transition_s_excluded": TRANSITION_S}
    for name, sub in [("all", steady)] + [(mc, steady[steady.machine == mc]) for mc in sorted(steady.machine.unique())]:
        r = {}
        for det in detectors:
            r[det] = _metrics(sub.label, sub[f"{det}_flag"], sub[det])
            quiet = sub[sub.label == 0]
            r[det]["false_alarms_per_hour"] = round(quiet[f"{det}_flag"].sum() / (len(quiet) / 3600), 1) if len(quiet) else None
            r[det]["recall_by_fault"] = sub[sub.label == 1].groupby("fault")[f"{det}_flag"].mean().round(3).to_dict()
            r[det]["recall_by_intensity"] = sub[sub.label == 1].groupby("intensity")[f"{det}_flag"].mean().round(3).to_dict()
            ctrl = sub[sub.phase == "control"]
            r[det]["flag_rate_normal_control"] = round(float(ctrl[f"{det}_flag"].mean()), 3) if len(ctrl) else None
            delays = {}
            for (run, fault, inten), g in d[d.phase == "fault"].groupby(["run", "fault", "intensity"]):
                hit = g[g[f"{det}_flag"]]
                delays.setdefault(f"{fault}/{inten}", []).append(float(hit.s_since_change.iloc[0]) if len(hit) else None)
            r[det]["first_flag_after_s"] = delays
        flt = sub[sub.label == 1]
        ctrl = sub[sub.phase == "control"]
        r["random_forest"] = {"accuracy_during_faults": round(float((flt.rf_says == flt.fault).mean()), 3) if len(flt) else None,
                              "accuracy_by_intensity": flt.assign(ok=flt.rf_says == flt.fault).groupby("intensity").ok.mean().round(3).to_dict(),
                              "normal_control_said_normal": round(float((ctrl.rf_says == "normal").mean()), 3) if len(ctrl) else None,
                              "said_during_normal_control": ctrl.rf_says.value_counts().head(3).to_dict(),
                              "accuracy_by_fault": flt.assign(ok=flt.rf_says == flt.fault).groupby("fault").ok.mean().round(3).to_dict(),
                              "said_during_faults": flt.groupby("fault").rf_says.agg(lambda s: s.value_counts().head(3).to_dict()).to_dict(),
                              "said_during_quiet": sub[sub.phase.isin(["quiet", "recovery"])].rf_says.value_counts().head(4).to_dict()}
        r["agent_naming"] = {"accuracy_during_faults": round(float((flt.agent_says == flt.fault).mean()), 3) if len(flt) else None,
                             "accuracy_by_fault": flt.assign(ok=flt.agent_says == flt.fault).groupby("fault").ok.mean().round(3).to_dict()}
        report[name] = r
    RESULTS.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    out = RESULTS / f"score_{stamp}.json"
    out.write_text(json.dumps(report, indent=1, default=str))
    html = RESULTS / f"score_{stamp}.html"
    html.write_text(_html(report), encoding="utf-8")
    print(json.dumps(report["all"], indent=1, default=str))
    print(f"saved {out}\nsaved {html}")
    return report, html


def _html(report):
    """one readable page: a table per machine group, plus what the classifier said"""
    names = {"agent": "<b>Agent (what /diagnose uses)</b>", "iforest": "Isolation Forest, all rows (Ujjwal)", "copod": "COPOD (Ujjwal)", "gmm": "GMM (Avichal)"}
    pct = lambda v: "-" if v is None else f"{100 * v:.0f}%"
    caught = lambda v: ", ".join(k.replace("_intensive", "") + ": " + pct(x) for k, x in v["recall_by_fault"].items())
    parts = [f"<h1>Labelled fault test</h1><p>Machines: {', '.join(report['machines'])} &middot; "
             f"{report['steady_readings']} readings scored (the {report['transition_s_excluded']} s after each change "
             f"are left out). Nothing was trained on these readings.</p>"]
    for group in ["all"] + report["machines"]:
        r = report.get(group)
        if not r or (group != "all" and len(report["machines"]) == 1):
            continue
        rows = "".join(
            f"<tr><td>{names[d]}</td><td>{pct(v['precision'])}</td><td>{pct(v['recall'])}</td><td>{pct(v['f1'])}</td>"
            f"<td>{v['roc_auc']}</td><td>{v['false_alarms_per_hour']}</td><td>{pct(v.get('flag_rate_normal_control'))}</td>"
            f"<td>{caught(v)}</td></tr>"
            for d, v in r.items() if d in names)
        rf = r["random_forest"]
        by = ", ".join(f"{k}: {pct(x)}" for k, x in rf["accuracy_by_fault"].items())
        quiet = ", ".join(f"{k} ({n})" for k, n in rf["said_during_quiet"].items())
        strength = ", ".join(k + ": " + pct(x) for k, x in rf.get("accuracy_by_intensity", {}).items())
        parts.append(
            f"<h2>{'All machines' if group == 'all' else group}</h2>"
            "<table><tr><th>Detector</th><th>Precision</th><th>Recall</th><th>F1</th><th>ROC-AUC</th>"
            f"<th>False alarms / hour</th><th>Flagged during normal use</th><th>Caught, by fault</th></tr>{rows}</table>"
            f"<p><b>The agent named the fault correctly {pct(r['agent_naming']['accuracy_during_faults'])} of the time</b> "
            f"({', '.join(k + ': ' + pct(x) for k, x in r['agent_naming']['accuracy_by_fault'].items())}).</p>"
            f"<p><b>Random Forest alone named the fault correctly {pct(rf['accuracy_during_faults'])} of the time</b> ({by}).<br>"
            f"By strength: {strength}.<br>"
            f"During normal everyday use it said 'normal' {pct(rf.get('normal_control_said_normal'))} of the time.<br>"
            f"While the machine was quiet it said: {quiet}.</p>")
    parts.append("<p class=n>Precision: when it raised an alarm, how often something was really running. Recall: how much "
                 "of the fault time it caught. False alarms / hour: alarms while nothing was running. Flagged during normal use: "
                 "alarms during light everyday load (should be low).</p>")
    css = ("body{font-family:Segoe UI,Helvetica,sans-serif;max-width:980px;margin:32px auto;padding:0 16px;color:#222}"
           "table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border:1px solid #ddd;padding:6px 8px;"
           "text-align:left;font-size:14px}th{background:#f3f3f3}.n{color:#666;font-size:13px}")
    return f"<!DOCTYPE html><html><head><meta charset=utf-8><title>Fault test</title><style>{css}</style></head><body>{''.join(parts)}</body></html>"


if __name__ == "__main__":
    multiprocessing.freeze_support()
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    r.add_argument("--quick", action="store_true")
    r.add_argument("--no-score", action="store_true")
    r.add_argument("--upload", action="store_true", help="add the readings to the shared bucket (Windows runner)")
    s_ = sp.add_parser("score")
    s_.add_argument("files", nargs="+")
    s_.add_argument("--no-open", action="store_true")
    u = sp.add_parser("upload")
    u.add_argument("files", nargs="+")
    sp.add_parser("check-upload", help="send one tiny file to see whether uploading works")
    sp.add_parser("check-load", help="20 seconds of the heaviest step, to see whether this machine can run it")
    ad = sp.add_parser("add", help="add finished Windows runs to the Windows model's training data")
    ad.add_argument("files", nargs="+")
    sp.add_parser("fetch", help="Mac: download the Windows uploads into eval/results/windows/")
    a = ap.parse_args()
    if a.cmd == "run":
        path = _collect(a.quick, do_upload=a.upload)
        if not a.no_score:
            import webbrowser
            webbrowser.open(score([path])[1].resolve().as_uri())          # results page opens by itself
    elif a.cmd == "fetch":
        fetch()
    elif a.cmd == "add":
        add(a.files)
    elif a.cmd == "check-upload":
        sys.exit(0 if check_upload() else 1)
    elif a.cmd == "check-load":
        sys.exit(0 if check_load() else 1)
    elif a.cmd == "upload":
        sys.exit(0 if all([upload(f) for f in a.files]) else 1)
    else:
        rep, html = score(a.files)
        if not a.no_open:
            import webbrowser
            webbrowser.open(html.resolve().as_uri())
