"""Auto-watch: samples live telemetry in the background and opens an incident when something looks wrong for
WATCH_CONFIRM samples in a row. "Wrong" = the staged diagnosis raised an alarm (services/diagnosis.py) or the worst
measured stress is above THETA (0.30, Member 2), which also covers network load and works without trained models
(except memory on Windows, which the Windows model judges against the laptop's own usual level).
The incident carries the diagnosis when there is one, else it stays "pending". It never guesses a severity."""
import threading
import time

from .. import config
from ..db import now, store
from . import diagnosis, telemetry

DETECTED_BY = "staged diagnosis (services/diagnosis.py) or measured stress above THETA (0.30)"
RESOURCES = ["cpu", "memory", "disk", "network"]


class Watcher:
    def __init__(self):
        self.running = False
        self.last = None              # last sample
        self.streak = 0
        self.open_incident = None
        self._thread = None

    def start(self):
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._loop, daemon=True, name="watcher")
        self._thread.start()

    def stop(self):
        self.running = False

    def _loop(self):
        while self.running:
            try:
                self.check()
            except Exception as e:                 # keep watching even if one sample fails
                self.last = {"error": str(e), "at": now()}
            time.sleep(config.WATCH_EVERY)

    def check(self, snap=None):
        live = None
        if snap is None:
            snap = telemetry.snapshot()
            try:
                if diagnosis.ready():
                    live = diagnosis.diagnose_live()
            except RuntimeError:
                pass                                # still collecting the first samples
        stress = telemetry.stress(snap)
        above = [r for r in RESOURCES if stress[r] >= config.THETA]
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

    def status(self):
        return {"running": self.running, "every_s": config.WATCH_EVERY, "confirm_samples": config.WATCH_CONFIRM,
                "last": self.last, "open_incident": self.open_incident, "detected_by": DETECTED_BY,
                "simulated": False}


watcher = Watcher()
