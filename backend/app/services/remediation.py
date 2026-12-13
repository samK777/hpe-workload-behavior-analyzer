"""Applying a fix for real to one of the agent's own Docker containers:
safety check -> save the current limits -> apply -> measure for up to HORIZON s -> keep, or roll back.
Kept = the worst stress stays below THETA for STEADY measurements in a row. Nothing changes unless AUTO_APPLY=true.
Results here are real measurements (simulated: false).

What a cap means is the optimiser's own definition: the stress left on a resource is stress x cap. So each limit is set at the
reading that has that stress, and a resource that is not under stress is left alone."""
import logging
import threading
import time

from .. import config, jobs
from ..db import now, store
from . import containers as c, learning, telemetry
from .containers import DockerError
from .safety import check_settings

log = logging.getLogger("uvicorn.error")
STEADY = 3
MISSES = 3                   # measurements in a row that may fail before the fix is given up and undone
SHED_S = 15                  # how long a program gets to give memory back before the limit is set
ENFORCED = {"cpu_cap": "docker update --cpus", "mem_cap": "the program is told to give memory back, then docker update --memory",
            "io_cap": "cgroup io.max on the container", "net_cap": "tc bandwidth limit on the container's eth0",
            "workers": "number of worker processes (cpu, bursty, disk and stress workloads)",
            "priority": "docker update --cpu-shares: priority of normal work, so the container gets less"}
_busy, _lock = set(), threading.Lock()
left_alone = set()           # a person undid the fix here: auto mode does not try again


class Busy(RuntimeError):
    pass


def is_busy(container):
    return container in _busy


def plan(settings, before, host, kind=None):
    """knob -> {"unit", "value"}, or {"skip": why} when a knob changes nothing here. The disk limit is per direction (read, write),
    so each gets half."""
    r, out = before["readings"], {}
    knobs = {"cpu": "cpu_cap", "memory": "mem_cap", "disk": "io_cap", "network": "net_cap"}
    cpu, mem, disk, pkts = (telemetry.level(res, settings[k] * before[res]) for res, k in knobs.items())
    size = r["network_mbps"] * 1e6 / r["network_packets_per_s"] if r["network_packets_per_s"] else 1500
    values = {"cpu_cap": ("cpus", max(round(cpu / 100 * host["cpus"], 2), 0.05)),
              "mem_cap": ("bytes", max(int(mem / 100 * host["memory_bytes"]), 64 * 1024 ** 2)),
              "io_cap": ("bytes_per_s", int(disk * 1e6 / 2)), "net_cap": ("kbit_per_s", max(int(pkts * size * 8 / 1000), 64))}
    for res, knob in knobs.items():
        unit, v = values[knob]
        why = "cap is 1.0, nothing to limit" if settings[knob] >= 0.999 else f"{res} is not under stress" if before[res] <= 0 else None
        out[knob] = {"skip": why} if why else {"unit": unit, "value": v}
    out["workers"] = {"unit": "processes", "value": int(settings["workers"])} if kind in c.POOL_KINDS else \
        {"skip": f"a {kind or 'plain'} workload has no pool of workers"}
    out["priority"] = {"unit": "cpu_shares", "value": max(2, round(1024 * (1 - settings["priority"])))}
    return out


def _memory(container, limit):
    """ask the program to shrink first: a limit below what it uses would get it killed at once"""
    used = lambda: c._raw_stats(container)["mem_bytes"]                              # noqa: E731
    if used() > limit * 0.95:
        c.control(container, "memory_mb", max(limit * 0.85 / 1024 ** 2, 1))
        t0 = time.time()
        while used() > limit * 0.95:
            if time.time() - t0 > SHED_S:
                raise DockerError("the program did not give memory back, so the limit was not set (it would have been killed)")
            time.sleep(0.5)
    c.docker("update", "--memory", str(limit), "--memory-swap", str(limit), container)
    return f"docker update --memory {limit / 1024 ** 2:.0f} MiB"


def _set(container, knob, v):
    if knob == "cpu_cap":
        c.docker("update", "--cpus", str(v), container)
        return f"docker update --cpus {v}"
    if knob == "mem_cap":
        return _memory(container, v)
    if knob == "io_cap":
        return c.limit_disk(container, v)
    if knob == "net_cap":
        return c.limit_network(container, v)
    if knob == "workers":
        c.control(container, "workers", v)
        return f"{v} worker processes"
    c.docker("update", "--cpu-shares", str(v), container)
    return f"docker update --cpu-shares {v}"


def start_fix(container, settings, scenario, severity, source, incident_id=None, before=None):
    """apply_fix as a background job; before: the stress, when it was measured a moment ago"""
    return jobs.submit("fix", {"container": container, "settings": settings, "source": source, "auto_apply": config.AUTO_APPLY},
                       lambda p, progress: apply_fix(container, settings, scenario, severity, source, progress, incident_id, before), simulated=False)


def apply_fix(container, settings, scenario=None, severity=None, source=None, progress=None, incident_id=None, before=None):
    """Runs as a background job. Returns the measured outcome; a dry run when AUTO_APPLY is off."""
    check = check_settings(settings)
    if not check["passed"]:
        return {"applied": False, "safety_check": check, "simulated": False}
    kind = c.owned(container).get("hpe.kind")
    container = c.docker("inspect", "--format", "{{.Id}}", container)[:12]           # one name per container, whatever the caller used
    with _lock:
        if container in _busy:
            raise Busy(f"another fix is already running on {container}")
        _busy.add(container)
    try:
        return _apply(container, kind, settings, check, scenario, severity, source, progress, incident_id, before)
    finally:
        _busy.discard(container)


def _apply(container, kind, settings, check, scenario, severity, source, progress, incident_id, before):
    host = c.room(container)
    before = before or c.peak(container, host)
    steps = plan(settings, before, host, kind)
    skipped = {k: s["skip"] for k, s in steps.items() if "skip" in s}
    if not config.AUTO_APPLY:
        return {"applied": False, "dry_run": True, "safety_check": check, "settings": settings, "stress_before": before,
                "would_set": {k: s for k, s in steps.items() if "skip" not in s}, "skipped": skipped, "simulated": False,
                "note": "AUTO_APPLY is off, so nothing was changed"}

    previous = c.limits(container) | {"workers": c.control(container, "workers")}
    fix = store.insert("fixes", {"incident_id": incident_id, "container": container, "scenario": scenario, "severity": severity,
                                 "source": source, "settings": settings, "previous": previous, "status": "applying",
                                 "stress_before": before["worst"], "simulated": False})
    enforced, errors, history, speeds = {}, {}, [], []
    after, low, missed, t0 = None, 0, 0, time.time()
    recovery, problem = None, None
    try:
        for knob, s in steps.items():
            if "skip" not in s:
                try:
                    enforced[knob] = _set(container, knob, s["value"])
                except DockerError as e:
                    errors[knob] = str(e)
        while time.time() - t0 < config.HORIZON and low < STEADY:
            try:
                after, missed = c.measure(container, host), 0
            except DockerError as e:                 # one slow answer from Docker is no reason to undo a good fix
                missed += 1
                if missed == MISSES or not c.running(container):
                    raise
                log.warning("fix %s: measuring again after: %s", fix["id"], e)
                continue
            speeds.append(after["readings"])
            t = round(time.time() - t0, 1)
            history.append({"t_s": t, **{r: round(after[r], 4) for r in telemetry.RESOURCES + ["worst"]}})
            low = low + 1 if after["worst"] < config.THETA else 0
            if low == 1:
                recovery = t
            if progress:
                progress(int(t), int(config.HORIZON))
            time.sleep(max(config.MEASURE_EVERY - 1.0, 0))
    except Exception as e:                        # whatever happens, never leave a half-applied fix behind
        problem, low = str(e) or type(e).__name__, 0
        log.warning("fix %s stopped: %s", fix["id"], problem)
    try:
        crashed = not c.running(container)
    except DockerError as e:                          # Docker itself is gone: that says nothing about the container
        crashed, problem, low = False, str(e), 0
    recovered = low >= STEADY and not crashed
    if _teaches(container, scenario, source, recovered, crashed, problem):
        learning.record(scenario, settings, recovered, _work(before, speeds[-STEADY:]))
    result = {"applied": True, "fix_id": fix["id"], "container": container, "safety_check": check, "settings": settings,
              "enforced": enforced, "enforce_errors": errors, "skipped": skipped, "stress_before": before, "stress_after": after,
              "history": history, "recovered": recovered, "crashed": crashed, "recovery_time_s": recovery if recovered else None,
              "problem": problem, "simulated": False}
    done = {"enforced": enforced, "recovered": recovered, "stress_after": after["worst"] if after else None, "finished_at": now()}
    if recovered:
        store.update("fixes", fix["id"], {**done, "status": "kept", "recovery_time_s": recovery})
    else:
        reason = "container crashed" if crashed else problem or f"not recovered within {config.HORIZON:.0f}s"
        try:
            result["rollback"] = rollback(fix["id"], reason)
        except DockerError as e:                      # still in place, and it says so: "undo" works once Docker is back
            result["rollback"], result["rollback_error"] = None, str(e)
            done["status"] = "kept"
        store.update("fixes", fix["id"], done)
    return result


READING = {"cpu": "cpu_percent_of_vm", "memory": "memory_percent_of_vm", "disk": "disk_mbps", "network": "network_packets_per_s"}


def _work(before, after):
    """how much of its work the program can still do: the overloaded resource after the fix, compared with before"""
    name = READING[before["worst_resource"]]
    was = before["readings"][name]
    return sum(r[name] for r in after) / len(after) / was if after and was else 0.0


def _teaches(container, scenario, source, recovered, crashed, problem):
    """only a measured result of a fix the app chose itself; a test that was stopped or Docker going away says nothing about the fix"""
    if not scenario or source in (None, "given"):
        return False
    if crashed:
        try:
            c.owned(container)
        except (KeyError, DockerError):
            return False
        return True
    return recovered or not problem


REQUESTED, UNDO = "requested", "undo requested"


def rollback(fix_id, reason=REQUESTED):
    fix = store.get("fixes", fix_id)
    if fix is None:
        raise KeyError(f"no fix {fix_id}")
    if reason in (REQUESTED, UNDO):
        left_alone.add(fix["container"])
    if fix["status"] == "rolled_back":
        raise Busy(f"fix {fix_id} was already rolled back")
    container, prev, restored = fix["container"], fix["previous"], {}
    try:
        c.owned(container)
        there = True
    except KeyError:
        there, restored["container"] = False, "no longer exists, nothing to restore"
    if there:
        host, up = c.host(), c.running(container)
        mem = prev["Memory"] or host["memory_bytes"]                                 # 0 means "no limit": the whole Docker machine
        swap = prev["MemorySwap"] if prev["MemorySwap"] and prev["MemorySwap"] > 0 else None
        steps = {"cpu_cap": lambda: c.docker("update", "--cpus", str(prev["NanoCpus"] / 1e9 if prev["NanoCpus"] else host["cpus"]), container),
                 "mem_cap": lambda: c.docker("update", "--memory", str(mem), "--memory-swap", str(swap or mem), container),
                 "priority": lambda: c.docker("update", "--cpu-shares", str(prev.get("CpuShares") or 1024), container)}
        if not swap:
            steps["mem_swap"] = lambda: c.docker("update", "--memory-swap", "-1", container)
        if up:                                                                       # these live in the running container
            steps |= {"io_cap": lambda: c.limit_disk(container, "max"), "net_cap": lambda: c.unlimit_network(container),
                      "memory_mb": lambda: c.control(container, "memory_mb", "")}
            if prev.get("workers"):
                steps["workers"] = lambda: c.control(container, "workers", prev["workers"])
        for k, step in steps.items():
            for last in (False, True):                # a second try, because a limit left behind is worse than a short wait
                try:
                    step()
                    restored[k] = "as before the fix"
                    break
                except DockerError as e:
                    if last:
                        restored[k] = f"failed: {e}"
                    else:
                        time.sleep(1)
    row = store.insert("rollbacks", {"fix_id": fix_id, "container": container, "reason": reason, "restored": restored})
    store.update("fixes", fix_id, {"status": "rolled_back"})
    return row


def rollback_last():
    """undo the newest fix that is still in place"""
    fix = next((f for f in store.list("fixes", limit=100) if f["status"] == "kept"), None)
    return rollback(fix["id"], UNDO) if fix else None
