"""Why does it look wrong? The team's root-cause method (results/root-cause-analysis, and Eshita's and Arshita's RCA) on live
readings: compare each reading with its usual value and rank the readings by how far off they are.
  deviation = (value - median) / scale, scale = MAD, else IQR / 1.349, else standard deviation
The baseline is this machine's own last 30 minutes before the alarm; with fewer than 30 readings it is the team's normal
recordings from the same kind of machine. Cumulative counters are left out, as the team did.
It also lists the busiest programs, which the dataset could not do. These are leads, not proof of a cause."""
import numpy as np
import pandas as pd

from . import team_detectors

MIN_ROWS = 30                       # the team's own limit for trusting a baseline
NOW_S = 5                           # the reading explained is the mean of the last 5 s
SKIP_S = 10                         # the alarm window is not part of the baseline
NOTABLE = 3.0                       # deviations below this are within normal variation
# metric -> (resource, name, unit, smallest scale that counts: a quiet machine varies so little that any change looks huge)
METRICS = {"cpu_percent": ("CPU", "CPU use", "%", 5.0), "memory_percent": ("Memory", "Memory in use", "%", 2.0),
           "swap_percent": ("Memory", "Swap in use", "%", 4.0),
           "disk_read_mbps": ("Disk", "Disk reading", "MB/s", 8.0), "disk_write_mbps": ("Disk", "Disk writing", "MB/s", 8.0),
           "network_rx_mbps": ("Network", "Network download", "MB/s", 0.1), "network_tx_mbps": ("Network", "Network upload", "MB/s", 0.1),
           "gpu_percent": ("GPU", "GPU use", "%", 10.0)}


def levels(rows):
    """usual value and scale of each metric in these rows"""
    d = rows.reindex(columns=list(METRICS)).apply(pd.to_numeric, errors="coerce").dropna(axis=1, how="all")
    med, scale = team_detectors.robust_scale(d.to_numpy(float))
    return {c: {"median": float(m), "scale": float(s)} for c, m, s in zip(d.columns, med, scale)}


def explain(raw, fallback=None):
    """raw: collector rows, one per second, oldest first. fallback: levels() of the team's normal recordings"""
    before = raw.iloc[:-SKIP_S]
    own = len(before) >= MIN_ROWS
    usual = levels(before) if own else fallback
    if not usual:
        return None
    signals = []
    for c, (resource, name, unit, floor) in METRICS.items():
        now = pd.to_numeric(raw[c], errors="coerce").tail(NOW_S).mean() if c in raw else np.nan
        if c not in usual or not np.isfinite(now):
            continue
        dev = (now - usual[c]["median"]) / max(usual[c]["scale"], floor)
        signals.append({"metric": c, "resource": resource, "name": name, "value": round(float(now), 2), "unit": unit,
                        "usual": round(usual[c]["median"], 2), "deviation": round(float(dev), 1),
                        "direction": "higher" if dev > 0 else "lower"})
    signals.sort(key=lambda s: -abs(s["deviation"]))
    high = [s for s in signals if s["deviation"] >= NOTABLE]
    text = "; ".join(f"{s['name']} is {s['value']:g}{s['unit'] if s['unit'] == '%' else ' ' + s['unit']}, usually {s['usual']:g}" for s in high[:3])
    return {"resource": high[0]["resource"] if high else None, "text": text or "no single reading stands out",
            "signals": signals, "compared_with": f"this machine's last {len(before) // 60 or 1} min" if own else "the team's normal recordings",
            "note": "a lead, not proof of the cause"}
