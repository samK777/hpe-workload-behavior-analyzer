"""What this computer is, for questions such as "how much disk space is left?", and the sheet of facts that the online AI answers from."""
import platform
import re
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path

import psutil

from .. import config
from ..db import store
from . import containers

GB = 1024 ** 3
# what is asked for -> the words for it, the most special first
ASKED = {
    "battery": "battery charge charging charger plugged बैटरी चार्ज",
    "unseen": "gpu graphics graphic temperature ग्राफिक्स तापमान",
    "uptime": "uptime restarted restart reboot rebooted booted long since",
    "disk": "disk drive ssd storage space gb डिस्क जगह स्टोरेज jagah",
    "memory": "ram memory रैम मेमोरी",
    "processor": "processor cpu core cores chip प्रोसेसर सीपीयू कोर",
    "system": "windows macos linux system os version specs spec specifications",
}


@lru_cache(maxsize=1)
def processor():
    try:
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                return " ".join(winreg.QueryValueEx(k, "ProcessorNameString")[0].split())
        if sys.platform == "darwin":
            return subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=5).stdout.strip() or platform.machine()
        return re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())[1]
    except (OSError, TypeError, subprocess.TimeoutExpired):
        return platform.processor() or platform.machine()


def system():
    if sys.platform == "win32":
        return "Windows 11" if sys.getwindowsversion().build >= 22000 else f"Windows {platform.release()}"
    return f"macOS {platform.mac_ver()[0]}" if sys.platform == "darwin" else "Linux"


def specs():
    vm, disk = psutil.virtual_memory(), psutil.disk_usage(str(Path.home()))
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    minutes = int(time.time() - psutil.boot_time()) // 60
    return {"system": system(), "processor": processor(), "cores": psutil.cpu_count(logical=False) or psutil.cpu_count(),
            "memory_gb": f"{vm.total / GB:.0f}", "memory_free_gb": f"{vm.available / GB:.1f}",
            "disk_gb": f"{disk.total / GB:.0f}", "disk_free_gb": f"{disk.free / GB:.0f}",
            "hours": minutes // 60, "minutes": minutes % 60,
            "battery": battery and round(battery.percent), "plugged": bool(battery and battery.power_plugged)}


def asked(words):
    """which of these a sentence is about, or None"""
    return next((what for what, listed in ASKED.items() if words & set(listed.split())), None)


def sheet(at, say):
    """everything that was measured, in plain English. Only what is written here may be said about this computer"""
    s = specs()
    level = {p: say(at.level(p)) for p in at.stress if p in ("cpu", "memory", "disk", "network")}
    out = [f"System: {s['system']}. Processor: {s['processor']}, {s['cores']} cores. Memory: {s['memory_gb']} GB in total, {s['memory_free_gb']} GB free. "
           f"Disk: {s['disk_gb']} GB in total, {s['disk_free_gb']} GB free. On for {s['hours']} hours and {s['minutes']} minutes. "
           + (f"Battery: {s['battery']}%, {'plugged in' if s['plugged'] else 'not charging'}. " if s["battery"] is not None else "No battery. ")
           + "Temperature, fan and graphics card: not measured.",
           "Right now: " + ", ".join(f"{p} {at.now(p)} ({level[p]})" for p in level) + "."]
    for part, name in (("cpu", "CPU"), ("memory", "memory")):
        out.append(f"Programs using the most {name}: " + ", ".join(f"{'this tool' if n.startswith('@') else n} {use:.0f}%" for n, use in at.busiest(part, 5)) + ".")
    d = at.diagnosis
    out.append("Check for problems: " + (f"a problem was found, it looks like {d['workload_type'].replace('_', ' ')}." if d and d["problem"] else
                                         "no problem was found." if d else "not enough readings yet."))
    try:
        run = [w["kind"] for w in containers.list_workloads() if w.get("state") in (None, "running")]
        out.append(f"Tests running: {', '.join(run) or 'none'}.")
    except containers.DockerError:
        out.append("Tests: Docker is not ready, so no test can run right now.")
    fixes = store.list("fixes", limit=200)
    last = next((f for f in fixes if f.get("stress_after") is not None), None)
    out.append(f"Problems written down: {len(store.list('incidents', limit=200))}. Fixes tried: {len(fixes)}, worked: {sum(1 for f in fixes if f.get('recovered'))}."
               + (f" The last fix: stress went from {last['stress_before']:.2f} to {last['stress_after']:.2f}, "
                  f"{'it worked' if last.get('recovered') else 'it did not help and was undone'}." if last else ""))
    out.append(f"Fixes {'change the test box for real' if config.AUTO_APPLY else 'are only shown, not applied (practice)'}.")
    return "\n".join(out)
