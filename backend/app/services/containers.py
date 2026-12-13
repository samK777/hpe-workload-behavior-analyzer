"""The agent's own Docker containers: starting test workloads, measuring them, and setting limits on them.
Only containers started by the agent (label hpe.agent=1) are ever touched."""
import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import time
from functools import lru_cache
from pathlib import Path

from .. import config
from . import telemetry

log = logging.getLogger("uvicorn.error")
_building = threading.Lock()
KINDS = ["cpu", "memory", "disk", "network", "bursty", "stress", "normal"]
POOL_KINDS = ["cpu", "bursty", "disk", "stress"]           # kinds with a number of workers that can change
BUILD = {"Dockerfile": config.BACKEND_DIR / "workload/Dockerfile", "runner.py": config.BACKEND_DIR / "workload/runner.py",
         "generators": config.SRC_DIR / "collection/hpe_workload_generators.py"}
BOX_EXTRA_MB, BOX_FULL = 12, 0.785                         # memory test: what Python itself needs, and how full the box gets (high, but a fix can help)
TOOLS_IMAGE = "hpe-agent-tc"       # tiny alpine + iproute2, built on first use: sets network and disk limits from outside
TOOLS_DOCKERFILE = "FROM alpine:3.20\nRUN apk add --no-cache iproute2\n"


# why Docker could not do it -> what a person can do about it. The console knows these words too (frontend/src/lib/problems.ts)
WHY = {"not_installed": "Docker is not installed. Tests and fixes need it: https://www.docker.com/products/docker-desktop",
       "not_running": "Docker is not running. Open Docker Desktop (or run: colima start), wait until it is ready and try again",
       "not_allowed": "This user may not use Docker. On Linux: sudo usermod -aG docker $USER, then log in again",
       "wrong_mode": "Docker is set to Windows containers; switch Docker Desktop to Linux containers",
       "no_answer": "Docker is not answering right now. Wait a moment and try again",
       "build_failed": "The test box could not be built. This needs internet the first time. Check the connection and try again"}
OFF = re.compile(r"cannot connect to the docker daemon|failed to connect to the docker api|is the docker daemon running|error during connect|docker_engine", re.I)


class DockerError(RuntimeError):
    """reason: one of WHY, or "failed" with Docker's own words"""
    def __init__(self, message="", reason="failed"):
        super().__init__(WHY.get(reason) or message or "Docker could not do this")
        self.reason, self.said = reason, message


def docker(*args, check=True, stdin=None, timeout=180):
    if not shutil.which("docker"):
        raise DockerError(reason="not_installed")
    try:
        r = subprocess.run(["docker", *args], capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, input=stdin)
    except subprocess.TimeoutExpired:
        raise DockerError(f"docker {args[0]} did not answer within {timeout} s", "no_answer")
    except OSError as e:
        raise DockerError(str(e), "not_installed")
    if r.returncode != 0:
        said = r.stderr.strip() or r.stdout.strip()
        if "permission denied" in said.lower() and "docker.sock" in said:
            raise DockerError(said, "not_allowed")
        if OFF.search(said):                                    # also when check is False: "no answer" must not be read as "nothing there"
            raise DockerError(said, "not_running")
        if check:
            raise DockerError(said)
    return r.stdout.strip()


def docker_status():
    try:
        info = json.loads(docker("info", "--format", "{{json .}}", timeout=20))
        if not info.get("NCPU"):
            raise DockerError(reason="not_running")
        if info.get("OSType") != "linux":
            raise DockerError(reason="wrong_mode")
        return {"available": True, "cpus": info["NCPU"], "memory_bytes": info["MemTotal"],
                "server_version": info["ServerVersion"], "cgroup": info.get("CgroupVersion")}
    except DockerError as e:
        return {"available": False, "error": str(e), "reason": e.reason}
    except (ValueError, KeyError):
        return {"available": False, "error": WHY["no_answer"], "reason": "no_answer"}


def host():
    s = docker_status()
    if not s["available"]:
        raise DockerError(s.get("error", ""), s.get("reason", "not_running"))
    return s


# ------------------------------------------------------------------ workloads
def _image():
    """the workload image, rebuilt when one of its files changes"""
    with _building:                                                # a second press waits for the first build
        return _build_image()


def _build_image():
    tag = "hpe-agent-workload:" + hashlib.sha256(b"".join(p.read_bytes() for p in BUILD.values())).hexdigest()[:12]
    if not docker("images", "-q", tag):
        with tempfile.TemporaryDirectory() as d:                   # only these three files are sent to Docker
            for name, to in [("Dockerfile", "Dockerfile"), ("runner.py", "runner.py"), ("generators", "hpe_workload_generators.py")]:
                (Path(d) / to).write_bytes(BUILD[name].read_bytes())
            _build("-t", tag, d)
    return tag


def _build(*args, stdin=None):
    """one more try after a failed download, then a plain reason"""
    for last in (False, True):
        try:
            return docker("build", "-q", *args, stdin=stdin, timeout=600)
        except DockerError as e:
            if last or e.reason != "failed":
                log.error("docker build: %s", e.said)
                raise DockerError(e.said, "build_failed") if e.reason == "failed" else e
            time.sleep(3)


def prepare(tries=20):
    """build both images before anybody needs them; waits for Docker to start"""
    for _ in range(tries):
        if docker_status()["available"]:
            try:
                _image()
                _tools()
            except DockerError as e:                                  # the first test tries again and tells the person
                log.warning("the test box was not prepared: %s", e)
            return
        time.sleep(5)


def start_workload(kind, memory_mb=600, intensity="medium"):
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    host()
    image = _image()
    box = []
    if kind == "memory":                                           # its own small memory to fill, so nobody's laptop has to be filled for a test
        size = int((memory_mb + BOX_EXTRA_MB) / BOX_FULL * 1024 ** 2)
        box = ["--memory", str(size), "--memory-swap", str(size), "--label", f"hpe.box_bytes={size}"]
    cid = docker("run", "-d", "--init", *box, "--label", f"{config.AGENT_LABEL}=1", "--label", f"hpe.kind={kind}",
                 "--label", f"hpe.intensity={intensity}", "--label", f"hpe.memory_mb={memory_mb}", image, kind, intensity, str(memory_mb))
    return {"container": cid[:12], "kind": kind, "intensity": intensity, "memory_mb": memory_mb, "image": image}


def list_workloads():
    out = docker("ps", "-a", "--filter", f"label={config.AGENT_LABEL}=1", "--format", "{{json .}}")
    rows = [json.loads(line) for line in out.splitlines() if line.strip()]
    labels = [dict(kv.split("=", 1) for kv in r["Labels"].split(",") if "=" in kv) for r in rows]
    return [{"container": r["ID"], "name": r["Names"], "status": r["Status"], "state": r.get("State"),
             "kind": lb.get("hpe.kind"), "intensity": lb.get("hpe.intensity")} for r, lb in zip(rows, labels)]


def stop_workload(container):
    owned(container)
    docker("rm", "-f", container)
    return {"container": container, "removed": True}


def owned(container):
    """labels of one of the agent's containers; refuses any other"""
    try:
        labels = json.loads(docker("inspect", "--type", "container", "--format", "{{json .Config.Labels}}", "--", container) or "{}") or {}
    except DockerError as e:
        if "no such" in str(e).lower():
            raise KeyError(f"no container {container}")
        raise
    if labels.get(config.AGENT_LABEL) != "1":
        raise PermissionError(f"{container} was not started by the agent; refusing to touch it")
    return labels


def running(container):
    return docker("inspect", "--format", "{{.State.Running}}", container, check=False) == "true"


# ------------------------------------------------------------------ measuring
def _bytes(s):
    s = s.strip()
    units = {"B": 1, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12,
             "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3, "TiB": 1024 ** 4}
    for u in sorted(units, key=len, reverse=True):
        if s.endswith(u):
            return float(s[: -len(u)]) * units[u]
    return float(s or 0)


def _network(container):
    d = "/sys/class/net/eth0/statistics/"
    out = docker("exec", container, "cat", d + "tx_packets", d + "rx_packets", d + "tx_bytes", d + "rx_bytes", check=False).split()
    return (int(out[0]) + int(out[1]), int(out[2]) + int(out[3])) if len(out) == 4 else (0, 0)


def _raw_stats(container):
    d = json.loads(docker("stats", "--no-stream", "--format", "{{json .}}", container) or "{}")
    if "MemUsage" not in d or "--" in d["MemUsage"]:
        raise DockerError(f"container {container} is not running")
    rd, wr = (_bytes(x) for x in d["BlockIO"].split("/"))
    pkts, nbytes = _network(container)
    return {"t": time.time(), "cpu": float(d["CPUPerc"].rstrip("%") or 0), "mem_bytes": _bytes(d["MemUsage"].split("/")[0]),
            "block": rd + wr, "pkts": pkts, "net_bytes": nbytes}


@lru_cache(maxsize=256)
def _box_bytes(container):
    return int(owned(container).get("hpe.box_bytes", 0))            # labels never change


def room(container, on=None):
    """what this container can fill: the Docker machine, but for a memory test the memory its box was started with"""
    on = on or host()
    return {**on, "memory_bytes": _box_bytes(container) or on["memory_bytes"]}


def measure(container, on=None):
    """stress of one container on the optimiser's 0..1 scale (CPU and memory as a share of room())"""
    return samples(container, on, 1)[0]


def samples(container, on=None, times=3):
    """a few measurements in a row, oldest first. `docker stats` itself watches for a second or more, so no extra waiting is needed"""
    on = room(container, on)
    raw = [_raw_stats(container) for _ in range(times + 1)]
    return [_between(a, b, on) for a, b in zip(raw, raw[1:])]


def _between(a, b, on):
    dt = max(b["t"] - a["t"], 1e-3)
    disk_mbps = max(b["block"] - a["block"], 0) / 1e6 / dt
    pkts = max(b["pkts"] - a["pkts"], 0) / dt
    cpu_pct = min(b["cpu"] / on["cpus"], 100.0)             # docker reports 100% per core
    mem_pct = 100 * b["mem_bytes"] / on["memory_bytes"]
    s = telemetry.scale(cpu_pct, mem_pct, disk_mbps, pkts)
    s["readings"] = {"cpu_percent_of_vm": round(cpu_pct, 2), "memory_percent_of_vm": round(mem_pct, 2),
                     "memory_mb": round(b["mem_bytes"] / 1e6, 1), "disk_mbps": round(disk_mbps, 2),
                     "network_packets_per_s": round(pkts),
                     "network_mbps": round(max(b["net_bytes"] - a["net_bytes"], 0) / 1e6 / dt, 2)}
    return s


def peak(container, on=None, seen=None):
    """highest level of each resource over a few measurements, so a load that comes in bursts is not measured while it rests"""
    seen = seen or samples(container, on)
    out = {r: max(s[r] for s in seen) for r in telemetry.RESOURCES}
    worst = max(out, key=out.get)
    return out | {"worst": out[worst], "worst_resource": worst,
                  "readings": {k: max(s["readings"][k] for s in seen) for k in seen[0]["readings"]}}


# ------------------------------------------------------------------ limits
def _tools():
    if not docker("images", "-q", TOOLS_IMAGE):
        _build("-t", TOOLS_IMAGE, "-", stdin=TOOLS_DOCKERFILE)
    return TOOLS_IMAGE


def tc(container, *args, check=True):
    """run tc inside the container's network namespace from a helper container (the workload needs no tc)"""
    return docker("run", "--rm", "--net", f"container:{container}", "--cap-add", "NET_ADMIN", _tools(), "tc", *args, check=check)


def limit_network(container, kbit):
    burst = max(4000, int(kbit * 1000 / 8 * 0.01))                          # 10 ms of traffic
    tc(container, "qdisc", "replace", "dev", "eth0", "root", "tbf", "rate", f"{kbit}kbit", "burst", str(burst), "latency", "400ms")
    return f"tc: at most {kbit / 1000:g} Mbit/s"


def unlimit_network(container):
    if "tbf" in tc(container, "qdisc", "show", "dev", "eth0"):
        tc(container, "qdisc", "del", "dev", "eth0", "root")


# docker cannot change a disk limit on a running container, so a helper writes it into that container's own cgroup (v2).
# /etc/hosts is a file on the disk Docker stores containers on, which is how the disk's number is found.
_IO = r'''dir=$(find /cg -type d -name "*$1*" | head -1); [ -n "$dir" ] || { echo "container cgroup not found" >&2; exit 1; }
dev=$(awk '$5=="/etc/hosts"{print $3}' /proc/self/mountinfo); s=/sys/dev/block/$dev
[ -e $s/partition ] && dev=$(cat $s/../dev); echo "$dev rbps=$2 wbps=$2" > "$dir/io.max"'''


def limit_disk(container, bytes_per_s):
    """bytes_per_s: a number, or "max" for no limit"""
    cid = docker("inspect", "--format", "{{.Id}}", container)
    docker("run", "--rm", "--privileged", "--cgroupns=host", "-v", "/sys/fs/cgroup:/cg", _tools(), "sh", "-c", _IO, "sh", cid, str(bytes_per_s))
    return "cgroup io.max: no limit" if bytes_per_s == "max" else f"cgroup io.max: at most {bytes_per_s / 1e6:.1f} MB/s reading and the same writing"


def control(container, name, value=None):
    """read (value None), write, or remove (value "") one of the workload's own settings, see workload/runner.py"""
    path = f"/tmp/hpe/{name}"
    if value is None:
        out = docker("exec", container, "cat", path, check=False)
        return int(out) if out.strip().isdigit() else None
    docker("exec", container, "sh", "-c", f"rm -f {path}" if value == "" else f"echo {int(value)} > {path}")


def limits(container):
    h = json.loads(docker("inspect", "--format", "{{json .HostConfig}}", container))
    return {k: h.get(k) or 0 for k in ("NanoCpus", "Memory", "MemorySwap", "CpuShares")}
