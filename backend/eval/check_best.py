"""Keeps the best version and compares it with the best saved score (eval/best_score.json). Two checks:
  - V3 runs the models never saw: the V3 models, used on macOS and Linux (and on Windows only if the Windows model is missing)
  - laptop_*: the Windows model on each laptop in data/fault_test/, trained without that laptop, average over laptops.
    Adding a laptop changes this average, so look at the per-laptop lines before saying a version got worse.
  Run it after any change to the models or rules, and before pushing.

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
from app.services import diagnosis, features, windows_model   # noqa: E402

BEST = Path(__file__).with_name("best_score.json")
TOLERANCE = 0.005                                        # half a point of noise is not "worse"
HIGHER_IS_BETTER = {"faults_named": True, "faults_named_new_session": True, "fault_time_caught_WIN": True, "fault_time_caught_MAC": True,
                    "normal_flagged_WIN": False, "normal_flagged_MAC": False,
                    "laptop_alarms_real": True, "laptop_fault_time_caught": True, "laptop_quiet_flagged": False,
                    "laptop_faults_named": True}
FAULTS = ["bursty", "cpu_intensive", "disk_intensive", "memory_intensive", "network_intensive", "stress"]


def held_out(df, X, X_hist, groups):
    """every row diagnosed by models trained without its group; same settings as train_models.py"""
    meta, models, y = features.meta(), diagnosis.load(), df.workload_type_encoded
    info, parts = meta["isolation_forest_normal"], []
    rf = dict(n_estimators=300, n_jobs=-1, random_state=42, class_weight="balanced")
    for tr, te in GroupKFold(3).split(X, y, groups):
        models["rf"] = RandomForestClassifier(**rf).fit(X.iloc[tr], y.iloc[tr])
        models["rf_history"] = RandomForestClassifier(
            min_samples_leaf=meta["random_forest_history"]["min_samples_leaf"], **rf).fit(X_hist.iloc[tr], y.iloc[tr])
        normal = X.iloc[tr][df.workload_type.iloc[tr] == "normal"]
        models["iso_normal"] = IsolationForest(n_estimators=300, max_samples=0.8, random_state=42, n_jobs=-1).fit(normal)
        info["threshold"] = float(np.quantile(-models["iso_normal"].score_samples(normal), info["quantile"]))
        for _, g in df.iloc[te].groupby("run_id", sort=False):
            st, _, _ = diagnosis.stages(g, X.loc[g.index], g.machine.iloc[0])
            parts.append(st.assign(true=g.workload_type.values, machine=g.machine.iloc[0]))
    return pd.concat(parts)


def new_laptop():
    """the whole Windows diagnosis on laptops its model never saw"""
    meta, models = features.meta(), diagnosis.load()
    runs = windows_model.laptops()
    ready, rows = {k: windows_model.prepare(d) for k, d in runs.items()}, {}
    for name, raw in runs.items():
        _, y, use = ready[name]
        models["windows"] = windows_model.fit([r for k, r in ready.items() if k != name])
        zeros = pd.DataFrame(0.0, index=raw.index, columns=meta["features_live"])    # only feeds the reported Isolation Forest
        st, _, _ = diagnosis.stages(raw, zeros, "WIN", windows_model.usual_level(raw))
        alarm, fault, right = st.alarm.to_numpy()[use], (y != "normal")[use], (st.workload_type.to_numpy() == y)[use]
        rows[name] = {"laptop_alarms_real": fault[alarm].mean(), "laptop_fault_time_caught": alarm[fault].mean(),
                      "laptop_quiet_flagged": alarm[~fault].mean(), "laptop_faults_named": (right & alarm)[fault].mean()}
        print(name, {k[7:]: f"{v:.0%}" for k, v in rows[name].items()},
              {f: round(float((right & alarm)[y[use] == f].mean()), 2) for f in FAULTS if (y[use] == f).any()})
    return pd.DataFrame(rows).T.mean().to_dict()


def score():
    if not diagnosis.ready():
        sys.exit("models missing: run train_models.py first")
    meta = features.meta()
    df = pd.read_csv(config.V3_CSV, low_memory=False)
    X = df[meta["features_live"]].fillna(meta["sentinel"])
    X_hist = features.history(X, meta["random_forest_history"]["window"], meta["sentinel"], df.run_id)
    session = df.run_id.str.extract(r"^(.*?_?\d{8}-\d{6})")[0].fillna(df.run_id)     # one recording sitting, many runs
    d, s7 = held_out(df, X, X_hist, df.run_id), held_out(df, X, X_hist, session)
    f, f7 = d[d.true != "normal"], s7[s7.true != "normal"]
    out = {"faults_named": float((f.workload_type == f.true).mean()),
           "faults_named_new_session": float((f7.workload_type == f7.true).mean())}
    for mc in ["WIN", "MAC"]:
        s = d[d.machine == mc]
        out[f"fault_time_caught_{mc}"] = float(s[s.true.isin(FAULTS)].alarm.mean())
        out[f"normal_flagged_{mc}"] = float(s[s.true == "normal"].alarm.mean())
    print(f.assign(ok=f.workload_type == f.true).groupby("true").ok.mean().round(2).to_dict())
    out |= new_laptop()
    return {k: round(float(v), 4) for k, v in out.items()}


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
