"""Applying fixes for real, on Docker test containers (Colima). Safety check -> save current limits -> apply ->
measure up to HORIZON s -> keep if the worst stress drops below THETA, otherwise roll back.
Only containers started by the agent (label hpe.agent=1) are ever touched. Nothing changes unless AUTO_APPLY=true.
Results here are real measurements (simulated: false). Member 3's rule checks plug into safety_check() later."""
import json
import shutil
import subprocess
import time

from .. import config
from ..db import now, store
from . import telemetry

IMAGE = "alpine:3.20"
WORKLOADS = {   # small stand-ins until the team's generators are wired in
    "cpu": "n=$(nproc); for i in $(seq $n); do (while :; do :; done) & done; wait",
    "memory": "dd if=/dev/zero of=/dev/shm/fill bs=1M count={mb} 2>/dev/null; sleep infinity",
    "disk": "while :; do dd if=/dev/zero of=/tmp/f bs=1M count=256 conv=fsync 2>/dev/null; rm -f /tmp/f; done",
    "network": "gw=$(ip route | awk '/default/{{print $3}}'); "
               "while :; do head -c 50000000 /dev/zero | nc -u -w1 $gw 9 2>/dev/null; done",
}
TC_IMAGE = "hpe-agent-tc"          # tiny alpine + iproute2, built on first use; run in the container's network
TC_DOCKERFILE = "FROM alpine:3.20\nRUN apk add --no-cache iproute2\n"
ENFORCED = {"cpu_cap": "docker update --cpus", "mem_cap": "docker update --memory", "io_cap": "docker update --blkio-weight",
            "net_cap": "tc tbf bandwidth limit on the container's eth0"}
NOT_ENFORCED = {"workers": "the test containers have no worker pool yet (team generators)",
                "priority": "not mapped to a container setting yet"}


class DockerError(RuntimeError):
    pass


def _docker(*args, check=True, stdin=None):
    if not shutil.which("docker"):
        raise DockerError("docker CLI not found (brew install docker colima; colima start)")
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=180, input=stdin)
    if check and r.returncode != 0:
        raise DockerError(r.stderr.strip() or r.stdout.strip())
    return r.stdout.strip()


def docker_status():
    try:
        info = json.loads(_docker("info", "--format", "{{json .}}"))
        return {"available": True, "cpus": info["NCPU"], "memory_bytes": info["MemTotal"],
                "server_version": info["ServerVersion"], "cgroup": info.get("CgroupVersion")}
    except Exception as e:
        return {"available": False, "error": str(e)}


def _host():
    s = docker_status()
    if not s["available"]:
        raise DockerError(s["error"])
    return s


# ------------------------------------------------------------------ test workloads (agent-owned containers)
def start_workload(kind, memory_mb=600):
    if kind not in WORKLOADS:
        raise ValueError(f"kind must be one of {list(WORKLOADS)}")
    cmd = WORKLOADS[kind].format(mb=memory_mb)
    args = ["run", "-d", "--label", f"{config.AGENT_LABEL}=1", "--label", f"hpe.kind={kind}"]
    if kind == "memory":
        args += ["--shm-size", f"{memory_mb + 64}m"]
    cid = _docker(*args, IMAGE, "sh", "-c", cmd)
    return {"container": cid[:12], "kind": kind, "image": IMAGE}


def list_workloads():
    out = _docker("ps", "-a", "--filter", f"label={config.AGENT_LABEL}=1", "--format", "{{json .}}")
    rows = [json.loads(line) for line in out.splitlines() if line.strip()]
    return [{"container": r["ID"], "name": r["Names"], "status": r["Status"], "state": r.get("State"),
             "kind": dict(kv.split("=", 1) for kv in r["Labels"].split(",") if "=" in kv).get("hpe.kind")}
            for r in rows]


def stop_workload(container):
    _owned(container)
    _docker("rm", "-f", container)
    return {"container": container, "removed": True}


def _owned(container):
    labels = _docker("inspect", "--format", "{{json .Config.Labels}}", container)
    if json.loads(labels or "{}").get(config.AGENT_LABEL) != "1":
        raise PermissionError(f"{container} was not started by the agent; refusing to touch it")


def _running(container):
    return _docker("inspect", "--format", "{{.State.Running}}", container, check=False) == "true"


# ------------------------------------------------------------------ measuring
def _bytes(s):
    s = s.strip()
    units = {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12,
             "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3, "TiB": 1024 ** 4}
    for u in sorted(units, key=len, reverse=True):
        if s.endswith(u):
            return float(s[: -len(u)]) * units[u]
    return float(s or 0)


def _packets(container):
    out = _docker("exec", container, "cat", "/sys/class/net/eth0/statistics/tx_packets",
                  "/sys/class/net/eth0/statistics/rx_packets", check=False)
    try:
        return sum(int(x) for x in out.split())
    except ValueError:
        return 0


def _raw_stats(container):
    out = _docker("stats", "--no-stream", "--format", "{{json .}}", container)
    d = json.loads(out)
    used = _bytes(d["MemUsage"].split("/")[0])
    rd, wr = (_bytes(x) for x in d["BlockIO"].split("/"))
    return {"t": time.time(), "cpu": float(d["CPUPerc"].rstrip("%") or 0), "mem_bytes": used, "block": rd + wr,
            "pkts": _packets(container)}


def measure(container, host=None, gap=1.0):
    """stress of one container on the optimiser's 0..1 scale (CPU and memory as a share of the Colima VM)"""
    host = host or _host()
    a = _raw_stats(container)
    time.sleep(gap)
    b = _raw_stats(container)
    dt = max(b["t"] - a["t"], 1e-3)
    disk_mbps = max(b["block"] - a["block"], 0) / 1e6 / dt
    pkts = max(b["pkts"] - a["pkts"], 0) / dt
    cpu_pct = b["cpu"] / host["cpus"]                       # docker reports 100% per core
    mem_pct = 100 * b["mem_bytes"] / host["memory_bytes"]
    s = telemetry.scale(cpu_pct, mem_pct, disk_mbps, pkts)
    s["readings"] = {"cpu_percent_of_vm": round(cpu_pct, 2), "memory_percent_of_vm": round(mem_pct, 2),
                     "memory_mb": round(b["mem_bytes"] / 1e6, 1), "disk_mbps": round(disk_mbps, 2),
                     "network_packets_per_s": round(pkts)}
    return s


# ------------------------------------------------------------------ safety, apply, rollback
def safety_check(settings):
    """inside the LO/HI safe ranges for every knob (same ranges as Member 3). Out of range = refused, not clipped."""
    problems = []
    for k, lo, hi in zip(config.KNOBS, config.LO, config.HI):
        if k not in settings:
            problems.append(f"{k} missing")
        elif not lo <= float(settings[k]) <= hi:
            problems.append(f"{k}={settings[k]} outside [{lo}, {hi}]")
    return {"passed": not problems, "problems": problems}


def _tc(container, *args, check=True):
    """run tc inside the container's network namespace from a helper container (the workload needs no tc)"""
    if not _docker("images", "-q", TC_IMAGE):
        _docker("build", "-q", "-t", TC_IMAGE, "-", stdin=TC_DOCKERFILE)
    return _docker("run", "--rm", "--net", f"container:{container}", "--cap-add", "NET_ADMIN", TC_IMAGE,
                   "tc", *args, check=check)


def _limits(container):
    h = json.loads(_docker("inspect", "--format", "{{json .HostConfig}}", container))
    return {"NanoCpus": h.get("NanoCpus", 0), "Memory": h.get("Memory", 0),
            "MemorySwap": h.get("MemorySwap", 0), "BlkioWeight": h.get("BlkioWeight", 0)}


def _plan(settings, host, mem_now):
    cpus = max(round(settings["cpu_cap"] * host["cpus"], 2), 0.01)
    mem = max(int(settings["mem_cap"] * mem_now), 16 * 1024 ** 2)
    weight = int(round(10 + settings["io_cap"] * 990))
    mbit = max(round(settings["net_cap"] * config.NET_BASE_MBIT), 1)
    return [("cpu_cap", ["update", "--cpus", str(cpus)]),
            ("mem_cap", ["update", "--memory", str(mem), "--memory-swap", str(mem)]),
            ("io_cap", ["update", "--blkio-weight", str(weight)]),
            ("net_cap", ["tc", "qdisc", "replace", "dev", "eth0", "root", "tbf", "rate", f"{mbit}mbit",
                         "burst", "32kbit", "latency", "400ms"])]


def apply_fix(container, settings, scenario=None, severity=None, source=None, progress=None, incident_id=None):
    """Runs as a background job when AUTO_APPLY is on. Returns the measured outcome."""
    check = safety_check(settings)
    if not check["passed"]:
        return {"applied": False, "safety_check": check, "simulated": False}
    _owned(container)
    host = _host()
    before = measure(container, host)
    plan = _plan(settings, host, before["readings"]["memory_mb"] * 1e6)
    if not config.AUTO_APPLY:
        return {"applied": False, "dry_run": True, "safety_check": check, "stress_before": before,
                "would_run": [" ".join(["docker", *a, container] if a[0] == "update" else ["tc", *a[1:], "(in", container + ")"])
                              for _, a in plan],
                "not_enforced": NOT_ENFORCED, "simulated": False,
                "note": "AUTO_APPLY is off, so nothing was changed"}

    previous = _limits(container)
    fix = store.insert("fixes", {"incident_id": incident_id, "container": container, "scenario": scenario, "severity": severity,
                                 "source": source, "settings": settings, "previous": previous,
                                 "status": "applying", "stress_before": before["worst"], "simulated": False})
    enforced, errors = {}, {}
    t0 = time.time()
    for knob, args in plan:
        try:
            if args[0] == "update":
                _docker(*args, container)
            else:
                _tc(container, *args[1:])
            enforced[knob] = " ".join(args)
        except DockerError as e:
            errors[knob] = str(e)

    # measure until recovered or HORIZON
    after, recovered, crashed, history = None, False, False, []
    while time.time() - t0 < config.HORIZON:
        if not _running(container):
            crashed = True
            break
        after = measure(container, host, gap=min(config.MEASURE_EVERY, 1.0))
        history.append({"t_s": round(time.time() - t0, 1), "worst": round(after["worst"], 4)})
        if progress:
            progress(int(time.time() - t0), int(config.HORIZON))
        if after["worst"] < config.THETA:
            recovered = True
            break
        time.sleep(max(config.MEASURE_EVERY - 1.0, 0))
    recovery = round(time.time() - t0, 1) if recovered else None

    result = {"applied": True, "fix_id": fix["id"], "container": container, "safety_check": check,
              "settings": settings, "enforced": enforced, "enforce_errors": errors, "not_enforced": NOT_ENFORCED,
              "stress_before": before, "stress_after": after, "history": history,
              "recovered": recovered, "crashed": crashed, "recovery_time_s": recovery, "simulated": False}
    if recovered:
        store.update("fixes", fix["id"], {"status": "kept", "stress_after": after["worst"], "recovered": True,
                                          "recovery_time_s": recovery, "enforced": enforced, "finished_at": now()})
    else:
        reason = "container crashed" if crashed else f"not recovered within {config.HORIZON:.0f}s"
        result["rollback"] = rollback(fix["id"], reason)
        store.update("fixes", fix["id"], {"status": "rolled_back", "recovered": False, "enforced": enforced,
                                          "stress_after": after["worst"] if after else None, "finished_at": now()})
    return result


def rollback(fix_id, reason="requested"):
    fix = store.get("fixes", fix_id)
    if fix is None:
        raise KeyError(f"no fix {fix_id}")
    container, prev = fix["container"], fix["previous"]
    restored = {}
    if _docker("inspect", container, check=False):
        host = _host()
        mem = prev["Memory"] or host["memory_bytes"]          # 0 means "no limit": restore to the whole VM
        swap = prev["MemorySwap"] if prev["MemorySwap"] and prev["MemorySwap"] > 0 else None
        mem_args = ["--memory", str(mem), "--memory-swap", str(swap or mem)]   # swap must be >= memory first
        for knob, args in [("cpu_cap", ["--cpus", str(prev["NanoCpus"] / 1e9 if prev["NanoCpus"] else host["cpus"])]),
                           ("mem_cap", mem_args),
                           ("mem_swap", None if swap else ["--memory-swap", "-1"]),
                           ("io_cap", ["--blkio-weight", str(prev["BlkioWeight"] or 500)])]:
            if args is None:
                continue
            try:
                _docker("update", *args, container)
                restored[knob] = " ".join(args)
            except DockerError as e:
                restored[knob] = f"failed: {e}"
        if "net_cap" in (fix.get("enforced") or {}) or fix["status"] == "applying":
            out = _tc(container, "qdisc", "del", "dev", "eth0", "root", check=False)
            restored["net_cap"] = "tc qdisc del dev eth0 root" + (f" ({out})" if out else "")
    row = store.insert("rollbacks", {"fix_id": fix_id, "container": container, "reason": reason, "restored": restored})
    store.update("fixes", fix_id, {"status": "rolled_back"})
    return row


def rollback_last():
    fixes = [f for f in store.list("fixes", limit=20) if f["status"] in ("kept", "applying")]
    if not fixes:
        return None
    return rollback(fixes[0]["id"], "undo requested")
