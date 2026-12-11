"""Auto-watch: samples live telemetry in the background and opens an incident when the worst resource stress
stays above THETA (0.30, Member 2) for WATCH_CONFIRM samples in a row. If the models in models/ are trained,
the incident carries their diagnosis (Random Forest workload type, Isolation Forest + COPOD flags); otherwise
it only records measured stress and the diagnosis stays "pending". It never guesses a severity."""
import threading
import time

from .. import config
from ..db import now, store
from . import diagnosis, telemetry

DETECTED_BY = "measured stress above THETA (0.30); then Random Forest + Isolation Forest + COPOD when trained"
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
        snap = snap or telemetry.snapshot()
        stress = telemetry.stress(snap)
        above = [r for r in RESOURCES if stress[r] >= config.THETA]
        self.streak = self.streak + 1 if above else 0
        self.last = {"at": now(), "stress": stress, "above_theta": above, "streak": self.streak}
        if above and self.streak >= config.WATCH_CONFIRM and self.open_incident is None:
            diag = {"detected_by": DETECTED_BY, "stress": stress, "above_theta": above, "models": "pending"}
            try:
                if diagnosis.ready():
                    diag = {**diag, **diagnosis.diagnose_live()}
            except RuntimeError:
                pass                                # still collecting the first samples
            self.open_incident = store.insert("incidents", {
                "source": "auto", "scenario": diag.get("scenario"), "severity": None, "telemetry": snap,
                "diagnosis": diag})
        elif not above and self.open_incident is not None:
            self.open_incident = None              # back to healthy: the next problem opens a new incident
        return self.last

    def status(self):
        return {"running": self.running, "every_s": config.WATCH_EVERY, "confirm_samples": config.WATCH_CONFIRM,
                "last": self.last, "open_incident": self.open_incident, "detected_by": DETECTED_BY,
                "simulated": False}


watcher = Watcher()
