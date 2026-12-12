"""Calls Ujjwal's member2_config_optimizer.py (src/optimization/config_optimizer/, unchanged). This file only changes how it is
called: one scenario per request, CSV loaded once, progress reporting, results returned instead of written.
Every number here comes from the optimiser's built-in simulator, so every result is marked simulated."""
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config
from ..core import member2_config_optimizer as m2

# config.py is the shared source for the knobs and safe ranges; make sure it matches the optimiser
assert m2.KNOBS == config.KNOBS and np.allclose(m2.LO, config.LO) and np.allclose(m2.HI, config.HI)
assert m2.THETA == config.THETA

TRIALS_DIR = config.DATA_DIR / "trials"
_scenarios = None


def load_scenarios(force=False):
    """Stress levels per scenario and severity. Built from the V3 CSV once, then read from a small cache."""
    global _scenarios
    if _scenarios is not None and not force:
        return _scenarios
    if config.SCENARIO_CACHE.exists() and not force:
        cached = json.loads(config.SCENARIO_CACHE.read_text())
        _scenarios = (pd.DataFrame(cached["rows"]), cached["meta"])
    else:
        if not config.V3_CSV.exists():
            raise FileNotFoundError(f"V3 dataset not found at {config.V3_CSV} (set V3_CSV in .env)")
        scen, meta = m2.build_scenarios(str(config.V3_CSV))
        config.SCENARIO_CACHE.write_text(json.dumps({"rows": scen.to_dict("records"), "meta": meta,
                                                     "source": str(config.V3_CSV)}, indent=1))
        _scenarios = (scen, meta)
    return _scenarios


def scenario(name, severity):
    scen, _ = load_scenarios()
    row = scen[(scen.scenario == name) & (scen.severity == severity)]
    if row.empty:
        raise KeyError(f"unknown scenario/severity: {name}/{severity}")
    r = row.iloc[0]
    p = np.array([r.p_cpu, r.p_memory, r.p_disk, r.p_network], dtype=float)
    return r, (p, float(r.sigma))


def _settings(x):
    return {k: float(np.rint(v) if k == "workers" else round(float(v), 4)) for k, v in zip(config.KNOBS, x)}


def _predicted(x, sc):
    o = m2.mean_outcomes(x, sc, m2.WEIGHTS, m2._CRN_BIG)
    return {"success": float(o["recovered"][0]), "mttr_s": float(o["t_rec"][0]), "resource_cost": float(o["rc"][0]),
            "collateral": float(o["coll"][0]), "latency": float(o["lat"][0]), "score": float(o["J"][0]),
            "worst_stress_after": float(o["worst_after"][0])}


def predict(settings, stress, sigma=0.06):
    """the simulator's outcome of these settings for any stress, not only the dataset's cases (simulated)"""
    x = np.array([[float(settings[k]) for k in config.KNOBS]])
    return _predicted(x, (np.array([stress[r] for r in ("cpu", "memory", "disk", "network")], dtype=float), sigma))


def search(stress, sigma=0.06, budget=40, seeds=(0, 1, 2)):
    """Best settings for a measured stress, chosen the way the full study chose its recommendations: the 5 best trials of each
    Bayesian search and the formula rule are compared on their average prediction (simulated)"""
    sc = (np.array([stress[r] for r in ("cpu", "memory", "disk", "network")], dtype=float), sigma)
    found = [m2.formula_config(sc[0])]
    for seed in seeds:
        X, y, _ = m2.run_search("bo", sc, m2.WEIGHTS, budget, seed, [])
        found += [X[k] for k in np.argsort(y)[:5]]
    found = [(s, predict(s, stress, sigma)) for s in map(_settings, found)]
    return min(found, key=lambda f: f[1]["score"])


class _TrialLog(list):
    """run_search appends one row per trial; this reports progress as it happens (no change to the search)."""

    def __init__(self, total, progress):
        super().__init__()
        self.total, self.progress = total, progress

    def append(self, row):
        super().append(row)
        if self.progress:
            self.progress(len(self), self.total)


def run(scenario_name, severity, method="bo", budget=100, seed=0, progress=None, job_id=None):
    """One optimiser run for one scenario + severity. Returns the best settings and the trial history."""
    if method not in m2.SEARCH:
        raise ValueError(f"method must be one of {list(m2.SEARCH)}")
    r, sc = scenario(scenario_name, severity)
    log = _TrialLog(budget, progress)
    X, y, clips = m2.run_search(method, sc, m2.WEIGHTS, int(budget), int(seed), log)
    best = int(np.argmin(y))
    x = X[best]
    within = bool(np.all((X >= m2.LO - 1e-9) & (X <= m2.HI + 1e-9)))
    trials = []
    for t, (xt, ct, lg) in enumerate(zip(X, clips, log), start=1):
        row = {"trial": t, **_settings(xt), "clipped_settings": int(ct),
               "within_safe_range": bool(np.all((xt >= m2.LO - 1e-9) & (xt <= m2.HI + 1e-9)))}
        row.update({name: float(v) for name, v in zip(m2.LOG_NAMES, lg)})
        row["rollback_needed"] = int(not row["recovered"])
        trials.append(row)
    if job_id:
        _save_trials(job_id, scenario_name, severity, method, seed, trials)
    return {"scenario": scenario_name, "severity": severity, "method": method, "method_name": m2.LABEL[method],
            "budget": int(budget), "seed": int(seed),
            "stress_before": {"cpu": float(r.p_cpu), "memory": float(r.p_memory), "disk": float(r.p_disk),
                              "network": float(r.p_network)},
            "best_settings": _settings(x), "best_trial": best + 1, "predicted": _predicted(x, sc),
            "formula_predicted": _predicted(m2.formula_config(sc[0]), sc),
            "all_within_safe_range": within, "simulated": True, "trials": trials}


def _save_trials(job_id, scenario_name, severity, method, seed, trials):
    """trial history stays a local file in trial_log.csv format, not in the database"""
    TRIALS_DIR.mkdir(parents=True, exist_ok=True)
    path = TRIALS_DIR / f"{job_id}.csv"
    cols = ["scenario", "severity", "method", "seed"] + list(trials[0].keys()) + ["simulated"]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for t in trials:
            w.writerow({"scenario": scenario_name, "severity": severity, "method": m2.LABEL[method], "seed": seed,
                        **t, "simulated": True})


def read_trials(job_id):
    path = TRIALS_DIR / f"{job_id}.csv"
    if not path.exists():
        return None
    return pd.read_csv(path).to_dict("records")


def recommendations(scenario_name=None, severity=None):
    """precomputed best settings from the full study (recommended_settings.csv)"""
    df = pd.read_csv(config.RECOMMENDED_CSV)
    if scenario_name:
        df = df[df.scenario == scenario_name]
    if severity:
        df = df[df.severity == severity]
    rows = df.to_dict("records")
    for row in rows:
        row["settings"] = {k: row.pop(k) for k in config.KNOBS}
        row["simulated"] = True
    return rows
