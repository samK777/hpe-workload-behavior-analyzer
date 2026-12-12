"""The Windows model: one Random Forest trained on real fault tests from Windows laptops (data/fault_test/).

Why it exists: models trained on the V3 dataset learned the fixed memory level of the one laptop it was recorded on. A
laptop that normally sits at 80% memory was called "memory_intensive" all day, and one that sits at 60% was never called it.
So CPU, memory and swap are measured here against the laptop's own usual level, the median of its last 30 minutes.
Disk and network speeds are used on a log scale. Every input looks only at the past: now, the last 5 s and the last 20 s.

The V3 Windows network runs are not used: that traffic stayed inside the laptop and Windows does not count it, so they
taught the models that an idle laptop is "network_intensive". Network steps without visible traffic are dropped here too.
GPU load is not in the fault test, so this model cannot name it."""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from .. import config

FILE = "windows_model.pkl"
RUNS_DIR = config.DATA_DIR / "fault_test"
LEVELS = ["cpu_percent", "cpu_core_max", "cpu_core_avg", "memory_percent", "swap_percent"]
RATES = ["disk_read_mbps", "disk_write_mbps", "network_rx_mbps", "network_tx_mbps"]
KEEP = ["phase", "fault", "intensity", "s_since_change", "machine"]      # kept with the readings in data/fault_test/
USUAL_S = 1800                  # seconds that decide what is usual for this laptop
WINDOWS_S = (5, 20)
SETTLE_S = 5                    # the first 5 s after a change are neither one thing nor the other
MIN_RX_MBPS = 0.5               # a network step with less traffic than this was not visible to Windows
SENTINEL = -999.0
PARAMS = dict(n_estimators=300, min_samples_leaf=20, class_weight="balanced", random_state=42, n_jobs=-1)


def usual_level(raw):
    """per second: the median of each level over the last 30 minutes, using only readings up to that second"""
    d = raw[LEVELS].apply(pd.to_numeric, errors="coerce")
    return d.rolling(USUAL_S, min_periods=1).median()


def build(raw, usual, groups=None):
    """model inputs, one row per second, oldest first; groups: run of each row, so windows never cross runs"""
    num = raw[LEVELS + RATES].apply(pd.to_numeric, errors="coerce")
    base = pd.DataFrame({c: num[c] - usual[c] for c in LEVELS} | {c: np.log1p(num[c].clip(lower=0)) for c in RATES}
                        | {"cpu_now": num["cpu_percent"]}, index=raw.index)
    g = base.groupby(np.zeros(len(base)) if groups is None else np.asarray(groups), sort=False)
    parts = [base] + [g.transform(lambda s, f=f, w=w: getattr(s.rolling(w, min_periods=1), f)()).add_suffix(f"_{f}{w}")
                      for w in WINDOWS_S for f in ("mean", "std", "max")]
    return pd.concat(parts, axis=1).fillna(SENTINEL)


def prepare(raw):
    """one fault-test recording -> (inputs, true answer per second, which seconds may be used)"""
    raw = raw.reset_index(drop=True)
    y = np.where(raw.phase == "fault", raw.fault, "normal")
    use = ((raw.s_since_change >= SETTLE_S) & (raw.phase != "warmup")).to_numpy(copy=True)
    for _, step in raw[(raw.phase == "fault") & (raw.fault == "network_intensive")].groupby("intensity"):
        if step.network_rx_mbps.median() < MIN_RX_MBPS:
            use[step.index] = False
    return build(raw, usual_level(raw)), y, use


def laptops():
    """name -> recording, one per Windows laptop"""
    return {p.stem: pd.read_csv(p) for p in sorted(RUNS_DIR.glob("windows_laptop_*.csv"))}


def fit(prepared):
    return RandomForestClassifier(**PARAMS).fit(pd.concat([X[use] for X, _, use in prepared]),
                                                np.concatenate([y[use] for _, y, use in prepared]))
