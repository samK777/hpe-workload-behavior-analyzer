"""Keeps the best version: scores the current staged diagnosis on V3 runs its models never saw and compares with the best
saved score (eval/best_score.json). Run it after any change to the models or rules, and before pushing.

run:  .venv/bin/python eval/check_best.py          exit code 1 if anything got worse
      .venv/bin/python eval/check_best.py --save   also store the new score, only if nothing got worse
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config                                   # noqa: E402
from app.services import diagnosis, features             # noqa: E402

BEST = Path(__file__).with_name("best_score.json")
TOLERANCE = 0.005                                        # half a point of noise is not "worse"
HIGHER_IS_BETTER = {"faults_named": True, "fault_time_caught_WIN": True, "fault_time_caught_MAC": True,
                    "normal_flagged_WIN": False, "normal_flagged_MAC": False}
FAULTS = ["bursty", "cpu_intensive", "disk_intensive", "memory_intensive", "network_intensive", "stress"]


def score():
    if not diagnosis.ready():
        sys.exit("models missing: run train_models.py first")
    meta, models = features.meta(), diagnosis.load()
    df = pd.read_csv(config.V3_CSV, low_memory=False)
    X = df[meta["features_live"]].fillna(meta["sentinel"])
    parts = []
    for tr, te in GroupKFold(3).split(X, df.workload_type, df.run_id):      # same settings as train_models.py
        models["rf"] = RandomForestClassifier(n_estimators=300, n_jobs=-1, random_state=42,
                                              class_weight="balanced").fit(X.iloc[tr], df.workload_type_encoded.iloc[tr])
        normal = X.iloc[tr][df.workload_type.iloc[tr] == "normal"]
        iso = IsolationForest(n_estimators=300, max_samples=0.8, random_state=42, n_jobs=-1).fit(normal)
        models["iso_normal"] = iso
        info = meta["isolation_forest_normal"]
        info["threshold"] = float(np.quantile(-iso.score_samples(normal), info["quantile"]))
        for _, g in df.iloc[te].groupby("run_id", sort=False):
            st, _, _ = diagnosis.stages(g, X.loc[g.index], g.machine.iloc[0])
            parts.append(st.assign(true=g.workload_type.values, machine=g.machine.iloc[0]))
    d = pd.concat(parts)
    f = d[d.true != "normal"]
    out = {"faults_named": float((f.workload_type == f.true).mean())}
    for mc in ["WIN", "MAC"]:
        s = d[d.machine == mc]
        out[f"fault_time_caught_{mc}"] = float(s[s.true.isin(FAULTS)].alarm.mean())
        out[f"normal_flagged_{mc}"] = float(s[s.true == "normal"].alarm.mean())
    return {k: round(v, 4) for k, v in out.items()}


def main():
    new = score()
    best = json.loads(BEST.read_text()) if BEST.exists() else {}
    worse = []
    for k, up in HIGHER_IS_BETTER.items():
        old = best.get(k)
        bad = old is not None and (old - new[k] if up else new[k] - old) > TOLERANCE
        worse += [k] if bad else []
        print(f"{k:24s} now {new[k]:.1%}" + ("" if old is None else f"   best {old:.1%}") + ("   WORSE" if bad else ""))
    if worse:
        sys.exit("got worse: " + ", ".join(worse) + ". Keep the old version.")
    if "--save" in sys.argv:
        BEST.write_text(json.dumps(new, indent=1) + "\n")
        print("saved as the new best")


if __name__ == "__main__":
    main()
