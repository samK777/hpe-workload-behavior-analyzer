"""Diagnosis with the team's saved models (models/*.pkl, made by train_models.py from Ujjwal's scripts).
Random Forest names the workload type; Isolation Forest and COPOD say whether the reading is unusual.
The scenario comes from the optimiser's own SCEN_MAP (scenario -> workload type), read backwards.
Severity is not predicted: the classifier was trained without intensity (it is not measurable live)."""
import joblib

from ..core import member2_config_optimizer as m2
from . import features

WORKLOAD_TO_SCENARIO = {wl: sc for sc, wl in m2.SCEN_MAP.items()}
_models = None


def load():
    global _models
    if _models is None and (features.MODELS_DIR / "random_forest.pkl").exists():
        d = features.MODELS_DIR
        _models = {"rf": joblib.load(d / "random_forest.pkl"), "iso": joblib.load(d / "isolation_forest.pkl"),
                   "copod": joblib.load(d / "copod.pkl"),
                   "gmm": joblib.load(d / "gmm.pkl") if (d / "gmm.pkl").exists() else None}
    return _models


def ready():
    return load() is not None and features.meta() is not None


def diagnose_features(X):
    m, meta = load(), features.meta()
    if m is None:
        raise RuntimeError("models not trained yet: run train_models.py")
    proba = m["rf"].predict_proba(X)[0]
    labels = [meta["labels"][int(c)] for c in m["rf"].classes_]
    order = proba.argsort()[::-1]
    workload = labels[order[0]]
    iso_score = float(-m["iso"].score_samples(X)[0])
    iso_flag = bool(m["iso"].predict(X)[0] == -1)
    cop_score = float(m["copod"].decision_function(X)[0])
    cop_flag = bool(cop_score > m["copod"].threshold_)
    flags = [("isolation_forest", iso_flag), ("copod", cop_flag)]
    gmm_out = None
    if m["gmm"] is not None:
        g = meta["gmm"]
        g_score = float(-m["gmm"].score_samples(X[g["features"]].values)[0])
        gmm_out = {"flag": g_score > g["threshold"], "score": round(g_score, 4), "threshold": round(g["threshold"], 4)}
        flags.append(("gmm", gmm_out["flag"]))
    cv = meta["random_forest"]["cv_groupkfold3"]["live"]
    return {
        "workload_type": workload, "confidence": round(float(proba[order[0]]), 4),
        "probabilities": {labels[i]: round(float(proba[i]), 4) for i in order},
        "scenario": WORKLOAD_TO_SCENARIO.get(workload),           # None for normal / idle / gpu workloads
        "severity": None,
        "anomaly": {"isolation_forest": {"flag": iso_flag, "score": round(iso_score, 4)},
                    "copod": {"flag": cop_flag, "score": round(cop_score, 4),
                              "threshold": round(float(m["copod"].threshold_), 4)},
                    "gmm": gmm_out,
                    "flagged_by": [n for n, f in flags if f]},
        "models": {"classifier": "Random Forest (Ujjwal)", "anomaly": ["Isolation Forest (Ujjwal)", "COPOD (Ujjwal)"] + (["GMM (Avichal)"] if m["gmm"] is not None else []),
                   "classifier_cv_accuracy": round(cv["accuracy_mean"], 4),
                   "classifier_cv_macro_f1": round(cv["macro_f1_mean"], 4),
                   "pending": ["XGBoost (Avichal)", "LightGBM (Arshita)", "KMeans (Arshita)", "HDBSCAN (Ashish)", "Eshita's anomaly model"]},
        "simulated": False,
    }


def diagnose_live():
    X, raw = features.latest()
    out = diagnose_features(X)
    out["reading"] = {k: raw.get(k) for k in ["timestamp", "cpu_percent", "memory_percent", "disk_read_mbps",
                                               "disk_write_mbps", "network_rx_mbps", "network_tx_mbps", "load_1m"]}
    return out
