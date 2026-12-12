"""Diagnosis in stages, each model doing the job it did best in the labelled fault test (eval/fault_test.py).

  1. Is something wrong?  any of
       - Isolation Forest trained on the team's normal rows only
       - Random Forest naming disk or stress (and memory, except on macOS: it calls a quiet Mac "memory_intensive")
       - measured CPU stress (3 s mean) at or above THETA, the optimiser's own 0.30 limit
     and it has to hold for 6 of the last 10 seconds, so a single spike is not a problem
  2. What is it?          the Random Forest that raised the alarm (disk, stress, memory); for everything else a second
                          Random Forest that also sees the last 20 s, which tells cpu_intensive from bursty;
                          the answer is the most common name over the alarming seconds. A load that has just started
                          looks bursty in a 20 s window, so CPU that rose once and stayed high 10 s is cpu_intensive
  3. Which fix?           scenario = the optimiser's own SCEN_MAP read backwards, only when stage 1 raised an alarm

On Windows, stages 1 and 2 come from one model trained on real fault tests from several laptops, which compares each
laptop with its own usual level (services/windows_model.py); the CPU stress check and the 6-of-10 rule stay the same.
The models above, trained on the V3 dataset, are used on macOS and Linux and if the Windows model is missing.

COPOD, GMM, the Isolation Forest fit on all rows, K-Means distance, cluster size and HDBSCAN still run and are reported, but
cannot raise an alarm: on the labelled fault tests none of them beats the models above (eval/team_detectors.py).
Severity is not predicted: matching readings to the dataset's severities was right only 38% of the time."""
import platform

import joblib
import numpy as np
import pandas as pd

from .. import config
from ..core import member2_config_optimizer as m2
from . import features, root_cause, team_detectors, telemetry, windows_model

WORKLOAD_TO_SCENARIO = {wl: sc for sc, wl in m2.SCEN_MAP.items()}
FILES = {"rf": "random_forest.pkl", "rf_history": "random_forest_history.pkl", "iso_normal": "isolation_forest_normal.pkl", "iso": "isolation_forest.pkl",
         "copod": "copod.pkl", "gmm": "gmm.pkl", "windows": windows_model.FILE, "team": team_detectors.FILE}
REQUIRED = ["rf", "rf_history", "iso_normal", "iso", "copod"]
CPU_MEAN_S = 3                  # samples (1 per second) averaged for the CPU stress check
CPU_HIGH, CPU_HELD_S = 60.0, 10      # "stayed high": at least 60% for 10 s
ALARM_N, ALARM_K = 10, 6    # chosen on held-out V3 runs: normal runs flagged 15% -> 12% (Windows), 6% -> 4% (Mac)
_models = None


BLIND_SPOTS = {"MAC": ["memory pressure: a quiet Mac and a loaded one look the same to the models"],
               "WIN": ["network load inside the same machine: Windows does not count that traffic",
                       "GPU load: the Windows fault test has none, so it cannot be named",
                       "high memory that has lasted more than about 15 minutes: it starts to count as usual"]}   # from the fault test


def load():
    global _models
    d = features.MODELS_DIR
    if _models is None and all((d / FILES[k]).exists() for k in REQUIRED):
        _models = {k: joblib.load(d / f) if (d / f).exists() else None for k, f in FILES.items()}
    return _models


def ready():
    m = features.meta()
    return m is not None and "random_forest_history" in m and load() is not None


def this_machine():
    return {"Windows": "WIN", "Darwin": "MAC"}.get(platform.system(), "LINUX")


def _just_started(cpu, window):
    """per second: CPU rose once inside the window and has stayed high since, for CPU_HELD_S or longer"""
    high = cpu.fillna(0).to_numpy() >= CPU_HIGH
    out = np.zeros(len(high), bool)
    for i in range(len(high)):
        w = high[max(0, i - window + 1): i + 1]
        held = len(w) if w.all() else int(np.argmin(w[::-1]))          # high seconds up to now
        out[i] = held >= CPU_HELD_S and not w[: len(w) - held].any()
    return out


def uses_windows_model(machine, usual):
    return machine == "WIN" and usual is not None and load()["windows"] is not None


def stages(raw, X, machine, usual=None):
    """stages 1 and 2 for every row. raw: collector rows, one per second, oldest first; X: their live features;
    usual: windows_model.usual_level of the same rows, needed for the Windows model"""
    m, meta = load(), features.meta()
    if uses_windows_model(machine, usual):
        return _stages_windows(raw, X, usual)
    proba = m["rf"].predict_proba(X)
    labels = np.array([meta["labels"][int(c)] for c in m["rf"].classes_])
    says = labels[proba.argmax(1)]
    cpu, cpu_stress = _cpu(raw)
    iso = -m["iso_normal"].score_samples(X)
    trusted = ["disk_intensive", "stress"] + ([] if machine == "MAC" else ["memory_intensive"])
    out = pd.DataFrame({
        "iso_normal": iso, "by_isolation_forest": iso > meta["isolation_forest_normal"]["threshold"],
        "by_random_forest": np.isin(says, trusted), "by_cpu_stress": cpu_stress >= config.THETA,
        "cpu_stress": cpu_stress, "rf_says": says})
    out["alarm_now"] = out.by_isolation_forest | out.by_random_forest | out.by_cpu_stress
    out["alarm"] = out.alarm_now.astype(int).rolling(ALARM_N, min_periods=1).sum() >= ALARM_K
    h = meta["random_forest_history"]
    long = np.array([meta["labels"][int(c)] for c in m["rf_history"].classes_])[
        m["rf_history"].predict_proba(features.history(X, h["window"], meta["sentinel"])).argmax(1)]
    name = np.where(out.by_random_forest, says, long)
    out["history_rf_says"] = long
    return _name(out, name, cpu, h["window"]), proba, labels


def _cpu(raw):
    cpu = pd.to_numeric(raw["cpu_percent"], errors="coerce").reset_index(drop=True)
    return cpu, np.array([telemetry.scale(c, 0, 0, 1)["cpu"] for c in cpu.rolling(CPU_MEAN_S, min_periods=1).mean().fillna(0)])


def _stages_windows(raw, X, usual):
    m, meta = load(), features.meta()
    proba = m["windows"].predict_proba(windows_model.build(raw, usual))
    labels = np.array([str(c) for c in m["windows"].classes_])
    says = labels[proba.argmax(1)]
    cpu, cpu_stress = _cpu(raw)
    iso = -m["iso_normal"].score_samples(X)
    out = pd.DataFrame({
        "iso_normal": iso, "by_isolation_forest": iso > meta["isolation_forest_normal"]["threshold"],       # reported only
        "by_windows_model": says != "normal", "by_cpu_stress": cpu_stress >= config.THETA,
        "cpu_stress": cpu_stress, "rf_says": says, "history_rf_says": says})
    out["alarm_now"] = out.by_windows_model | out.by_cpu_stress
    out["alarm"] = out.alarm_now.astype(int).rolling(ALARM_N, min_periods=1).sum() >= ALARM_K
    return _name(out, says, cpu, max(windows_model.WINDOWS_S)), proba, labels


def _name(out, name, cpu, window):
    """stage 2: one name per second from the names of the alarming seconds"""
    out["named_now"] = name
    final = []
    for i in range(len(out)):                        # while alarming: the most common name over the alarming seconds
        w = slice(max(0, i - ALARM_N + 1), i + 1)
        names = [n for n, a in zip(name[w], out.alarm_now.values[w]) if a and n != "normal"] if out.alarm.values[i] else []
        final.append(max(sorted(set(names)), key=names.count) if names else name[i])
    final = np.array(final, dtype=object)
    final[(final == "bursty") & _just_started(cpu, window)] = "cpu_intensive"
    final[out.alarm.values & (final == "normal")] = "unknown"              # something is wrong, but no model can name it
    out["workload_type"] = final
    return out


def diagnose(raw, X, machine=None, usual=None, readings=None):
    """diagnosis of the newest row; readings: everything kept (up to 30 min), to say what is usual in root_cause"""
    if not ready():
        raise RuntimeError("models not trained yet: run train_models.py")
    m, meta = load(), features.meta()
    machine = machine or this_machine()
    win = uses_windows_model(machine, usual)
    st, proba, labels = stages(raw, X, machine, usual) if win else stages(raw, X, machine)
    s, p, x = st.iloc[-1], proba[-1], X.iloc[[-1]]
    order = p.argsort()[::-1]
    alarm, window = bool(s.alarm), st.tail(ALARM_N)
    can_alarm = [("windows_model", "by_windows_model")] if win else [("isolation_forest", "by_isolation_forest"),
                                                                     ("random_forest", "by_random_forest")]
    reasons = [n for n, c in can_alarm + [("cpu_stress", "by_cpu_stress")] if alarm and window[c].any()]
    cop = float(m["copod"].decision_function(x)[0])
    others = {"isolation_forest_all_rows": {"flag": bool(m["iso"].predict(x)[0] == -1),
                                            "score": round(float(-m["iso"].score_samples(x)[0]), 4)},
              "copod": {"flag": bool(cop > m["copod"].threshold_), "score": round(cop, 4),
                        "threshold": round(float(m["copod"].threshold_), 4)},
              "gmm": None}
    if m["gmm"] is not None:
        g = meta["gmm"]
        score = float(-m["gmm"].score_samples(x[g["features"]].values)[0])
        others["gmm"] = {"flag": score > g["threshold"], "score": round(score, 4), "threshold": round(g["threshold"], 4)}
    if m["team"]:
        others |= team_detectors.report(m["team"], x, meta["sentinel"])
    cv = meta["random_forest"]["cv_groupkfold3"]["live"]
    out = {
        "problem": alarm, "alarm_raised_by": reasons, "alarming_seconds": f"{int(window.alarm_now.sum())} of {len(window)}",
        "workload_type": s.workload_type if alarm else "normal", "classifier_said": {"last_5s": s.rf_says, "last_20s": s.history_rf_says}, "confidence": round(float(p[order[0]]), 4),
        "probabilities": {labels[i]: round(float(p[i]), 4) for i in order},
        "scenario": WORKLOAD_TO_SCENARIO.get(s.workload_type) if alarm else None,     # None also for normal / gpu workloads
        "severity": None, "not_detectable_here": BLIND_SPOTS.get(machine, []),
        "anomaly": {"isolation_forest": {"flag": bool(s.by_isolation_forest), "score": round(float(s.iso_normal), 4),
                                         "threshold": round(meta["isolation_forest_normal"]["threshold"], 4)},
                    **others,
                    "note": "only isolation_forest can raise an alarm; the others are shown for comparison"},
        "models": {"classifier": "Random Forest + Random Forest with 20 s history (Ujjwal)", "alarm": "Isolation Forest trained on normal rows (Ujjwal)",
                   "compared": ["Isolation Forest on all rows (Ujjwal)", "COPOD (Ujjwal)"] + (["GMM (Avichal)"] if m["gmm"] is not None else [])
                   + [team_detectors.OWNERS[k] for k in m["team"] or {}],
                   "classifier_cv_accuracy": round(cv["accuracy_mean"], 4),
                   "classifier_cv_macro_f1": round(cv["macro_f1_mean"], 4),
                   "not_uploaded": ["XGBoost classifier (Avichal)", "LightGBM classifier (Arshita)"]},
        "root_cause": root_cause.explain(readings if readings is not None else raw, meta.get("normal_levels", {}).get(machine)) if alarm else None,
        "simulated": False,
    }
    why = out["root_cause"] and out["root_cause"]["resource"] and out["root_cause"]["text"]
    kind = out["workload_type"].replace("_intensive", "").replace("_", " ")
    out["summary"] = "Nothing looks wrong." if not alarm else \
        ("Something looks wrong, but the models cannot name it" if kind == "unknown" else f"Something looks wrong: {kind} load") + (f" ({why})." if why else ".")
    if win:
        w = meta["windows_model"]
        out["usual_level"] = {c: round(float(usual[c].iloc[-1]), 1) for c in ("cpu_percent", "memory_percent")}
        out["anomaly"]["note"] = "shown for comparison: on Windows the Windows model raises the alarm"
        out["models"] |= {"classifier": f"Random Forest trained on {len(w['laptops'])} Windows laptops (Ujjwal)",
                          "alarm": "the same Random Forest, and measured CPU stress",
                          "classifier_cv_accuracy": w["new_laptop"]["accuracy_mean"],
                          "classifier_cv_macro_f1": w["new_laptop"]["macro_f1_mean"]}
    return out


def diagnose_live():
    raw, X, usual = features.recent(min_samples=ALARM_N)
    out = diagnose(raw, X, usual=usual, readings=features.sampler.frame())
    if out["root_cause"]:
        out["root_cause"]["busiest_programs"] = telemetry.top_processes()
    last = raw.iloc[-1].to_dict()
    out["reading"] = {k: last.get(k) for k in ["timestamp", "cpu_percent", "memory_percent", "disk_read_mbps",
                                               "disk_write_mbps", "network_rx_mbps", "network_tx_mbps", "load_1m"]}
    return out
