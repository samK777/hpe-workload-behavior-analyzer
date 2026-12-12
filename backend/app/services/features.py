"""Live features in the same form as the V3 training data.
Raw readings come from the team's own collector (src/collection/hpe_collector.py, SystemCollector.collect, 1.0 s interval),
rolling features from preprocess.add_rolling_features (window 5), scaling from the train-split statistics saved in
models/model_meta.json. Nothing is re-implemented: only the CSV writer is swapped for an in-memory buffer."""
import json
import platform
import threading
import time
from collections import deque

import numpy as np
import pandas as pd

from .. import config
from ..core import hpe_collector, preprocess
from . import windows_model

MODELS_DIR = config.BACKEND_DIR / "models"
META_PATH = MODELS_DIR / "model_meta.json"
HISTORY = windows_model.USUAL_S                # samples kept (30 min, to know what is usual for this machine)


class Collecting(RuntimeError):
    """not enough live samples yet"""
    def __init__(self, have, need):
        super().__init__(f"collecting live samples: {have} of {need}")
        self.have, self.need = have, need


class _Rows:
    """stands in for csv.DictWriter + file so SystemCollector.collect() hands its row to us"""

    def __init__(self, sink):
        self.sink = sink

    def writerow(self, row):
        self.sink(row)

    def flush(self):
        pass


class LiveSampler:
    def __init__(self, interval=1.0):
        self.interval = interval
        self.rows = deque(maxlen=HISTORY)
        self.running = False
        self._lock = threading.Lock()
        self._collector = None

    def start(self):
        if self.running:
            return
        c = hpe_collector.SystemCollector(output_file=None)
        c.writer = c.file = _Rows(self._add)
        self._collector = c
        hpe_collector.psutil.cpu_percent(interval=None)                 # prime, as the collector's start() does
        hpe_collector.psutil.cpu_percent(interval=None, percpu=True)
        self.running = True
        threading.Thread(target=self._loop, daemon=True, name="live-sampler").start()

    def stop(self):
        self.running = False

    def _add(self, row):
        # preprocess.py keeps gpu_percent only for Windows rows (has_gpu = machine == "WIN"); Mac/Linux rows are NaN
        if platform.system() != "Windows":
            row["gpu_percent"] = np.nan
        with self._lock:
            self.rows.append(row)

    def _loop(self):
        nxt = time.monotonic()
        while self.running:
            nxt += self.interval
            try:
                self._collector.collect("live", "live", "unknown")
            except Exception:
                pass
            time.sleep(max(nxt - time.monotonic(), 0))

    def frame(self):
        with self._lock:
            return pd.DataFrame(list(self.rows))


sampler = LiveSampler()
_meta = None


def meta():
    global _meta
    if _meta is None and META_PATH.exists():
        _meta = json.loads(META_PATH.read_text())
    return _meta


def points(seconds):
    """the newest readings for a chart, oldest first"""
    cols = ["timestamp", "cpu_percent", "memory_percent", "swap_percent", "disk_read_mbps", "disk_write_mbps", "network_rx_mbps", "network_tx_mbps"]
    raw = sampler.frame().tail(int(seconds))
    if raw.empty:
        return []
    raw = raw[cols].astype(object)
    return raw.where(raw.notna(), None).to_dict("records")


def build(raw: pd.DataFrame, m=None):
    """raw collector rows (oldest first) -> scaled live feature rows, one per sample"""
    m = m or meta()
    df = raw.copy()
    df["run_id"] = "live"
    for c in preprocess.NUMERIC_FEATURE_COLS:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df = preprocess.add_rolling_features(df, window=m["rolling_window"])
    out = {}
    for col in m["features_live"]:
        raw_col = col[: -len("_scaled")]
        s = m["scaler"][raw_col]
        out[col] = (df[raw_col] - s["mean"]) / s["std"]
    return pd.DataFrame(out, index=df.index).fillna(m["sentinel"])


def history(X, window, sentinel, groups=None):
    """X plus mean, std and max of each raw feature over the last `window` seconds (never across runs)"""
    base = [c for c in X.columns if "_roll" not in c]
    g = X[base].replace(sentinel, np.nan).groupby(np.zeros(len(X)) if groups is None else np.asarray(groups), sort=False)
    parts = [X] + [g.transform(lambda s, f=f: getattr(s.rolling(window, min_periods=1), f)()).add_suffix(f"_h{f}")
                   for f in ("mean", "std", "max")]
    return pd.concat(parts, axis=1).fillna(sentinel)


def recent(min_samples=None, keep=60):
    """(raw rows, live features, usual level) for the newest `keep` samples, once a full rolling window has been collected"""
    m = meta()
    if m is None:
        raise RuntimeError("models not trained yet: run train_models.py")
    raw = sampler.frame()
    need = min_samples or m["rolling_window"]
    if len(raw) < need:
        raise Collecting(len(raw), need)
    usual = windows_model.usual_level(raw).tail(keep).reset_index(drop=True)
    raw = raw.tail(keep).reset_index(drop=True)
    return raw, build(raw, m), usual
