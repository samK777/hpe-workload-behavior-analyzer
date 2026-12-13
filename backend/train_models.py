"""Train once and save Ujjwal's models for the backend (no new modelling, same settings as the original scripts):
  - Random Forest   : train_classifiers_groupkfold.py  (300 trees, class_weight=balanced, random_state=42, -999 sentinel)
  - Isolation Forest: anomaly_detection_iforest_copod.py (300 trees, contamination 0.10, max_samples 0.8, random_state 42)
  - Random Forest with history: same model, plus mean/std/max of each input over the last 20 s, min_samples_leaf 5
  - Windows model   : Random Forest on real fault tests from Windows laptops, see app/services/windows_model.py
  - Team detectors  : K-Means distance (Arshita), cluster size (Eshita), HDBSCAN V3.3 (Ashish), see app/services/team_detectors.py
  - COPOD           : anomaly_detection_iforest_copod.py (contamination 0.10)
  - Isolation Forest, normal rows only: same settings, but fit on workload_type == normal and cut at the 99th percentile
    of those rows. This is the one /diagnose uses as an alarm: 87% of V3 is load runs, so the version fit on all rows
    learned that load is normal and failed the labelled fault test (eval/fault_test.py).

Two feature sets:
  full : all 54 *_scaled columns, exactly as in the original scripts (kept to reproduce the reported numbers)
  live : full minus 3 columns a live machine cannot supply honestly:
         intensity_encoded (set by the experiment, not measured) and network_packets_sent/recv
         (totals since boot - dropped in the dendrogram script for the same reason)
The backend uses the live set. Both are scored with the team protocol (GroupKFold(3) on run_id).

The scaler preprocess.py fitted was never saved, so it is rebuilt from the V3 train split with the same rules
and checked against the *_scaled columns already in the CSV before anything is trained.

run:  .venv/bin/python train_models.py            (writes models/)
"""
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from pyod.models.copod import COPOD
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import accuracy_score, precision_recall_fscore_support
from sklearn.model_selection import GroupKFold

sys.path.insert(0, str(Path(__file__).parent))
from app import config                                   # noqa: E402
from app.core import preprocess as pp                    # noqa: E402
from app.services.features import history                # noqa: E402
from app.services import features, language, root_cause, team_detectors, windows_model   # noqa: E402
from app.core import gmm_anomaly_detection as gmm_av     # noqa: E402  Avichal's script, unchanged

OUT = Path(__file__).parent / "models"
SCORES = Path(__file__).parent / "data/scores.json"
FOREST = dict(n_estimators=300, class_weight="balanced", random_state=42)
SENTINEL = -999.0
HISTORY_S, HISTORY_LEAF = 20, 5                 # second Random Forest: last 20 s, at least 5 rows per leaf
NORMAL_QUANTILE = 0.99                          # alarm only above 99% of the team's normal rows
NOT_LIVE = ["intensity_encoded_scaled", "network_packets_sent_scaled", "network_packets_recv_scaled"]


def rebuild_scaler(df):
    """mean/std per raw feature from the train split, following preprocess.py step 8"""
    train = df["split"] == "train"
    params, worst = {}, 0.0
    for sc in [c for c in df.columns if c.endswith("_scaled")]:
        raw = sc[: -len("_scaled")]
        vals = df.loc[train, raw]
        if raw.startswith("gpu_percent"):                 # NaN-capable: pandas std (ddof=1) on non-NaN rows
            vals = vals.dropna()
            mean, std = float(vals.mean()), float(vals.std())
        else:                                             # StandardScaler: population std (ddof=0)
            mean, std = float(vals.mean()), float(vals.std(ddof=0))
        params[raw] = {"mean": mean, "std": std}
        diff = ((df[raw] - mean) / std - df[sc]).abs().max()
        worst = max(worst, float(0.0 if pd.isna(diff) else diff))
    return params, worst


def group_cv(make, X, y, groups):
    accs, f1s = [], []
    for tr, te in GroupKFold(n_splits=3).split(X, y, groups):
        assert not set(groups.iloc[tr]) & set(groups.iloc[te])
        m = make().fit(X.iloc[tr], y.iloc[tr])
        p = m.predict(X.iloc[te])
        accs.append(accuracy_score(y.iloc[te], p))
        f1s.append(precision_recall_fscore_support(y.iloc[te], p, average="macro", zero_division=0)[2])
    return {"accuracy_mean": float(np.mean(accs)), "accuracy_std": float(np.std(accs)),
            "macro_f1_mean": float(np.mean(f1s)), "macro_f1_std": float(np.std(f1s)),
            "fold_accuracy": [float(a) for a in accs]}


def train_gmm(df, live, scores):
    """Avichal's GMM, using its own functions: 2,000-row stratified samples (seed 42), full covariance,
    reg_covar 1e-3, n_init 3, K by BIC over 2..15, score = negative log-likelihood, flag top 10%.
    His 47 features minus intensity_encoded (not measurable live) = 46.
    His cut is the top 10% of the scored test sample; that cut is saved as a fixed threshold for live use."""
    feats = [c for c in live if not c.startswith("gpu_percent")]
    train, test = df[df["split"] == "train"], df[df["split"] == "test"]
    tr = gmm_av.stratified_sample(train, gmm_av.SAMPLE_N, gmm_av.MAIN_SEED)
    te = gmm_av.stratified_sample(test, gmm_av.SAMPLE_N, gmm_av.MAIN_SEED)
    Xtr, Xte = tr[feats].values, te[feats].values
    k = scores.get("gmm_k", lambda: min(gmm_av.K_RANGE, key=lambda k: gmm_av.fit_gmm(Xtr, k, gmm_av.MAIN_SEED).bic(Xtr)))
    model = gmm_av.fit_gmm(Xtr, k, gmm_av.MAIN_SEED)
    score = -model.score_samples(Xte)
    from sklearn.metrics import roc_auc_score
    auc = float(roc_auc_score((te["workload_type"] == "stress").astype(int), score))
    threshold = float(np.quantile(score, 1 - gmm_av.FLAG_FRAC))
    joblib.dump(model, OUT / "gmm.pkl", compress=3)
    print(f"GMM (Avichal): {len(feats)} features, K={k}, ROC-AUC vs stress {auc:.3f}, threshold {threshold:.2f}")
    return {"features": feats, "k_bic": k, "threshold": threshold, "roc_auc_vs_stress_proxy": auc,
            "params": {"covariance": "full", "reg_covar": gmm_av.REG_COVAR, "n_init": gmm_av.N_INIT,
                       "sample_n": gmm_av.SAMPLE_N, "seed": gmm_av.MAIN_SEED},
            "source": "gmm_anomaly_detection.py (Avichal; reconstructed script, see src/anomaly_detection/gmm/README.md)"}


def train_windows(scores):
    """scored on each laptop by a model that never saw it, then fit on all of them"""
    runs = {k: windows_model.prepare(d) for k, d in windows_model.laptops().items()}

    def new_laptop():
        for name, (X, y, use) in runs.items():
            p = windows_model.fit([r for k, r in runs.items() if k != name]).predict(X[use])
            yield float(accuracy_score(y[use], p)), float(precision_recall_fscore_support(y[use], p, average="macro", zero_division=0)[2])
    accs, f1s = zip(*scores.get("windows", lambda: list(new_laptop())))
    joblib.dump(windows_model.fit(list(runs.values())), OUT / windows_model.FILE, compress=3)
    print(f"Windows model: {len(runs)} laptops, on a laptop it never saw: accuracy {np.mean(accs):.4f}, macro F1 {np.mean(f1s):.4f}")
    return {"laptops": list(runs), "params": windows_model.PARAMS, "usual_level_s": windows_model.USUAL_S,
            "new_laptop": {"accuracy_mean": round(float(np.mean(accs)), 4), "macro_f1_mean": round(float(np.mean(f1s)), 4),
                           "accuracy_by_laptop": dict(zip(runs, [round(a, 4) for a in accs])),
                           "note": "per second, each laptop scored by a model trained on the others"}}


def train_language():
    model, scores = language.train()
    joblib.dump(model, OUT / language.FILE, compress=3)
    print("language model:", scores)
    return scores


class Scores:
    """Measuring how good the models are takes most of the training time and gives the same result for the same data and code. So the
    results are kept in data/scores.json, with a fingerprint of both. Anything else, or --scores: everything is measured again."""
    def __init__(self):
        files = [config.V3_CSV, *sorted(windows_model.RUNS_DIR.glob("windows_laptop_*.csv")), Path(__file__), *map(Path, (gmm_av.__file__, features.__file__,
                 windows_model.__file__, team_detectors.__file__))]
        self.key = hashlib.md5(b"".join(f.read_bytes().replace(b"\r\n", b"\n") for f in files)).hexdigest()
        saved = json.loads(SCORES.read_text()) if SCORES.exists() else {}
        self.current = saved.get("key") == self.key
        self.known = saved["scores"] if self.current and "--scores" not in sys.argv else {}

    def get(self, name, measure):
        if name not in self.known:
            self.known[name] = measure()
        return self.known[name]

    def save(self):
        SCORES.write_text(json.dumps({"key": self.key, "sklearn": sklearn.__version__, "scores": self.known}, indent=1) + "\n")


def main():
    t0 = time.time()
    df = pd.read_csv(config.V3_CSV, low_memory=False)
    full = [c for c in df.columns if c.endswith("_scaled")]
    live = [c for c in full if c not in NOT_LIVE]
    print(f"{len(df)} rows, {df.run_id.nunique()} runs, {len(full)} full / {len(live)} live features")

    scaler, worst = rebuild_scaler(df)
    print(f"scaler rebuilt; max difference vs CSV *_scaled columns = {worst:.2e}")
    assert worst < 1e-6, "rebuilt scaler does not reproduce the CSV - stop"

    labels = (df[["workload_type_encoded", "workload_type"]].drop_duplicates()
              .sort_values("workload_type_encoded"))
    label_names = labels.workload_type.tolist()
    assert labels.workload_type_encoded.tolist() == list(range(len(label_names)))

    y, groups = df["workload_type_encoded"], df["run_id"]
    rf = lambda: RandomForestClassifier(**FOREST, n_jobs=-1)  # noqa

    OUT.mkdir(exist_ok=True)
    X_live = df[live].fillna(SENTINEL)
    model = rf().fit(X_live, y)
    joblib.dump(model, OUT / "random_forest.pkl", compress=3)

    X_hist = history(X_live, HISTORY_S, SENTINEL, groups)
    rfh = lambda: RandomForestClassifier(**FOREST, n_jobs=-1, min_samples_leaf=HISTORY_LEAF)  # noqa
    scores = Scores()
    cv = {name: scores.get(name, lambda: group_cv(make, X, y, groups))
          for name, make, X in [("full", rf, df[full].fillna(SENTINEL)), ("live", rf, X_live), ("history", rfh, X_hist)]}
    for name, s in cv.items():
        print(f"RF GroupKFold(3) {name}: accuracy {s['accuracy_mean']:.4f} +/- {s['accuracy_std']:.4f}, macro F1 {s['macro_f1_mean']:.4f}")
    joblib.dump(rfh().fit(X_hist, y), OUT / "random_forest_history.pkl", compress=3)

    iso = IsolationForest(n_estimators=300, contamination=0.10, max_samples=0.8, random_state=42, n_jobs=-1).fit(X_live)
    joblib.dump(iso, OUT / "isolation_forest.pkl", compress=3)
    X_normal = X_live[df["workload_type"] == "normal"]
    iso_n = IsolationForest(n_estimators=300, max_samples=0.8, random_state=42, n_jobs=-1).fit(X_normal)
    joblib.dump(iso_n, OUT / "isolation_forest_normal.pkl", compress=3)
    iso_n_threshold = float(np.quantile(-iso_n.score_samples(X_normal), NORMAL_QUANTILE))
    cop = COPOD(contamination=0.10).fit(X_live)
    joblib.dump(cop, OUT / "copod.pkl", compress=3)

    stress = (df["workload_type"] == "stress").astype(int)
    from sklearn.metrics import roc_auc_score
    iso_score = iso.score_samples(X_live)
    anomaly = {"isolation_forest": {"roc_auc_vs_stress_proxy": float(roc_auc_score(stress, -iso_score)),
                                    "flag_rate": float((iso_score < iso.offset_).mean())},
               "copod": {"roc_auc_vs_stress_proxy": float(roc_auc_score(stress, cop.decision_scores_)),
                         "flag_rate": float(cop.labels_.mean()), "threshold": float(cop.threshold_)}}
    print("anomaly (fit on all rows, live features):", json.dumps(anomaly))

    team = team_detectors.fit(X_live, df["split"] == "train", SENTINEL)
    joblib.dump(team, OUT / team_detectors.FILE, compress=3)
    rates = scores.get("flagged", lambda: {k: round(float(f.mean()), 4) for k, (_, _, f) in team_detectors.flags(team, X_live, SENTINEL).items()})
    print("team detectors, share of the dataset flagged:", rates)

    gmm_meta = train_gmm(df, live, scores)
    win_meta = train_windows(scores)
    language_meta = train_language()
    scores.save()

    meta = {
        "created_at": datetime.now(timezone.utc).isoformat(), "seconds": round(time.time() - t0, 1),
        "dataset": str(config.V3_CSV), "dataset_md5": hashlib.md5(config.V3_CSV.read_bytes()).hexdigest(),
        "rows": int(len(df)), "runs": int(df.run_id.nunique()),
        "features_live": live, "features_full": full, "not_live": NOT_LIVE, "sentinel": SENTINEL,
        "scaler": scaler, "scaler_max_diff_vs_csv": worst, "labels": label_names,
        "rolling_window": pp.ROLLING_WINDOW, "collector_interval_s": 1.0,
        "random_forest": {"params": FOREST,
                          "cv_groupkfold3": cv, "trained_on": "all rows, live features",
                          "source": "train_classifiers_groupkfold.py (Ujjwal)"},
        "gmm": gmm_meta, "windows_model": win_meta, "language": language_meta,
        "normal_levels": {mc: root_cause.levels(g) for mc, g in df[df["workload_type"] == "normal"].groupby("machine")},
        "team_detectors": {k: {"name": team_detectors.OWNERS[k], "dataset_flagged": r} for k, r in rates.items()},
        "random_forest_history": {"window": HISTORY_S, "min_samples_leaf": HISTORY_LEAF, "cv_groupkfold3": cv["history"],
                                  "inputs": "live features + mean, std and max of each over the last 20 s"},
        "isolation_forest_normal": {"threshold": iso_n_threshold, "quantile": NORMAL_QUANTILE, "rows": int(len(X_normal)),
                                    "trained_on": "V3 rows with workload_type == normal, live features"},
        "anomaly": anomaly | {"source": "anomaly_detection_iforest_copod.py (Ujjwal)", "contamination": 0.10},
        "versions": {"sklearn": sklearn.__version__, "pandas": pd.__version__, "numpy": np.__version__},
    }
    (OUT / "model_meta.json").write_text(json.dumps(meta, indent=1))
    print(f"saved models/ in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
