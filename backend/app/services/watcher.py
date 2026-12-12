"""Auto-watch, two loops.

This machine: every WATCH_EVERY s; an incident is opened when something looks wrong WATCH_CONFIRM times in a row. "Wrong" = the
staged diagnosis raised an alarm (services/diagnosis.py) or the worst measured stress is above THETA (0.30, Member 2), which also
covers network load and works without trained models (except memory on Windows, which the Windows model judges against the laptop's
own usual level). It is only reported: the agent never changes programs it did not start.

The agent's own containers: the same stress limit on each running one, in at least WATCH_CONFIRM of its last SAMPLES measurements.
  manual  : the incident says what is wrong
  approve : the incident also carries the fix that passed the safety rules, waiting for POST /fix/apply
  auto    : that fix is applied, measured, and rolled back if it does not help; one try per problem, then a person decides;
            a container whose fix a person has undone goes back to waiting for approval"""
import logging
import threading
import time
from collections import deque

from .. import config
from ..db import now, store
from . import containers, diagnosis, remediation, safety, telemetry

DETECTED_BY = "staged diagnosis (services/diagnosis.py) or measured stress above THETA (0.30)"
SAMPLES = 5                       # recent measurements kept per container
log = logging.getLogger("uvicorn.error")


class Watcher:
    def __init__(self):
        self.running = False
        self.last = None              # last sample
        self.streak = 0
        self.open_incident = None
        self.container_incidents = {}        # container -> its open incident
        self.containers_note = None
        self._seen = {}                      # container -> last stress measurements
        self._run = 0                        # start() after stop() must not leave the old loops running as well

    def start(self):
        if self.running:
            return
        self.running = True
        self._run += 1
        for work, name in [(self.check, "watcher"), (self.check_containers, "container-watcher")]:
            threading.Thread(target=self._loop, args=(work, self._run), daemon=True, name=name).start()

    def stop(self):
        self.running = False

    def _loop(self, work, run):
        while self.running and run == self._run:
            try:
                work()
            except Exception as e:                 # keep watching even if one sample fails
                log.warning("watch: %s: %s", type(e).__name__, e)
                if work == self.check:
                    self.last = {"error": str(e), "at": now()}
            time.sleep(config.WATCH_EVERY)

    @staticmethod
    def diagnose():
        """the live diagnosis, or None while models or samples are missing"""
        try:
            return diagnosis.diagnose_live() if diagnosis.ready() else None
        except RuntimeError:
            return None

    # -------------------------------------------------------------- this machine
    def check(self, snap=None):
        live = None
        if snap is None:
            snap, live = telemetry.snapshot(), self.diagnose()
        stress = telemetry.stress(snap)
        above = [r for r in telemetry.RESOURCES if stress[r] >= config.THETA]
        if live and "usual_level" in live and "memory" in above:
            above.remove("memory")                  # some laptops always sit at 80%: the Windows model judges memory instead
        wrong = bool(above) or bool(live and live["problem"])
        self.streak = self.streak + 1 if wrong else 0
        self.last = {"at": now(), "stress": stress, "above_theta": above, "streak": self.streak,
                     "alarm_raised_by": live["alarm_raised_by"] if live else None}
        if wrong and self.streak >= config.WATCH_CONFIRM and self.open_incident is None:
            diag = {"detected_by": DETECTED_BY, "stress": stress, "above_theta": above, "models": "pending"}
            diag = {**diag, **(live or {})}
            self.open_incident = store.insert("incidents", {
                "source": "auto", "scenario": diag.get("scenario"), "severity": None, "telemetry": snap,
                "diagnosis": diag})
        elif not wrong and self.open_incident is not None:
            self.open_incident = None              # back to healthy: the next problem opens a new incident
        return self.last

    # -------------------------------------------------------------- the agent's containers
    def check_containers(self):
        status = containers.docker_status()
        self.containers_note = None if status["available"] else status["error"]
        if not status["available"]:
            return
        up = [w for w in containers.list_workloads() if w["state"] == "running"]
        for gone in set(self._seen) - {w["container"] for w in up}:
            self._seen.pop(gone)
            self.container_incidents.pop(gone, None)
        for w in up:
            c = w["container"]
            if remediation.is_busy(c):              # a fix is running: its own job measures it
                self._seen.pop(c, None)
                continue
            try:
                stress = containers.measure(c, status)
            except containers.DockerError:          # stopped a moment ago
                continue
            seen = self._seen.setdefault(c, deque(maxlen=SAMPLES))
            seen.append(stress)
            high = sum(s["worst"] >= config.THETA for s in seen)
            if high >= config.WATCH_CONFIRM and c not in self.container_incidents:
                self._open(w, list(seen))
            elif high == 0 and len(seen) == SAMPLES:
                self.container_incidents.pop(c, None)

    def _open(self, w, seen):
        worst = {r: max(s[r] for s in seen) for r in telemetry.RESOURCES}
        scenario = safety.scenario_of(seen)
        severity = safety.nearest_severity(scenario, worst)
        fix = safety.fix_for(scenario, worst) if config.FIX_MODE != "manual" else None
        auto = config.FIX_MODE == "auto" and w["container"] not in remediation.left_alone
        step = ("no fix prepared: fix mode is manual" if fix is None else "a person has to decide" if not fix["approved"]
                else "waiting for approval" if not auto else "fixing now" if config.AUTO_APPLY else "dry run: AUTO_APPLY is off")
        row = store.insert("incidents", {"source": "auto", "scenario": scenario, "severity": severity, "telemetry": seen[-1]["readings"], "diagnosis": {
            "detected_by": "measured stress above THETA (0.30)", "container": w["container"], "kind": w["kind"], "stress": worst,
            "fix": fix, "next_step": step}})
        self.container_incidents[w["container"]] = row
        if auto and fix["approved"]:
            remediation.start_fix(w["container"], fix["settings"], scenario, severity, f"{fix['source']}, applied by auto mode", row["id"])

    def status(self):
        return {"running": self.running, "every_s": config.WATCH_EVERY, "confirm_samples": config.WATCH_CONFIRM,
                "last": self.last, "open_incident": self.open_incident, "detected_by": DETECTED_BY,
                "container_incidents": list(self.container_incidents.values()), "containers_note": self.containers_note,
                "fix_mode": config.FIX_MODE, "simulated": False}


watcher = Watcher()
