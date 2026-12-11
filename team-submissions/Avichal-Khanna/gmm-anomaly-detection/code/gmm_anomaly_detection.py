#!/usr/bin/env python3
"""
GMM anomaly detection - HPE workload analyser.

STATUS: RECONSTRUCTED FROM THE REPORT (GMM_Anomaly_Detection.pdf), NOT THE ORIGINAL SCRIPT.
The original gmm_anomaly_detection.py was not available. This script follows the method
described in the report. It has NOT been run on the real dataset, so it is not verified
that it reproduces the report's numbers. Compare its output with results/*.csv before
claiming a match. Column names are assumptions; adjust the CONFIG / CLI args if needed.

Method (from the report):
  * stratified sample (by workload_type) of 2,000 train rows and 2,000 test rows
  * 47 scaled feature columns (gpu_percent columns and the 2 running-total packet columns excluded)
  * GaussianMixture, full covariance, reg_covar=0.001, n_init=3, K chosen by BIC over 2..15
  * anomaly score = negative log-likelihood; flag top 10% of test rows
  * check: ROC-AUC of score vs "stress" rows (stand-in, not true labels)
  * comparators: IsolationForest(200 trees), COPOD (own implementation)
  * main seed 42 + repeat seeds 0..7

Usage:
  python gmm_anomaly_detection.py --train TRAIN.csv --test TEST.csv --out results_rerun
  python gmm_anomaly_detection.py --data ALL_MERGED_PREPROCESSED_V3_2.csv --split-col split --out results_rerun
"""
import argparse, os, warnings
import numpy as np
import pandas as pd
from sklearn.mixture import GaussianMixture
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score, adjusted_rand_score, normalized_mutual_info_score

warnings.filterwarnings("ignore")

# ---------------- CONFIG (from the report) ----------------
SAMPLE_N = 2000
MAIN_SEED = 42
REPEAT_SEEDS = list(range(8))
K_RANGE = range(2, 16)
REG_COVAR = 1e-3
N_INIT = 3
FLAG_FRAC = 0.10
IF_TREES = 200
EXPECTED_FEATURES = 47
LABEL_COL = "workload_type"      # ASSUMPTION
STRESS_VALUE = "stress"          # ASSUMPTION
MACHINE_COL = "machine"          # ASSUMPTION
INTENSITY_COL = "intensity"      # ASSUMPTION
EXCLUDE_SUBSTRINGS = ["gpu_percent", "network_packets_sent", "network_packets_recv"]  # ASSUMPTION


def pick_features(df, explicit=None):
    if explicit:
        return explicit
    cols = [c for c in df.columns if c.endswith("_scaled")
            and not any(s in c for s in EXCLUDE_SUBSTRINGS)]
    if len(cols) != EXPECTED_FEATURES:
        print(f"WARNING: found {len(cols)} feature columns, report used {EXPECTED_FEATURES}. "
              f"Pass --features-file to set them explicitly.")
    return cols


def stratified_sample(df, n, seed, label=LABEL_COL):
    """Proportional sample per workload type; rounding per group (may give n+/-1 rows)."""
    parts = []
    for _, g in df.groupby(label):
        k = int(round(n * len(g) / len(df)))
        parts.append(g.sample(n=min(k, len(g)), random_state=seed))
    return pd.concat(parts).sample(frac=1.0, random_state=seed).reset_index(drop=True)


def copod_fit_score(Xtr, Xte):
    """Own short COPOD implementation (empirical copula outlier detection). Not pyod."""
    n, d = Xtr.shape
    skew = pd.DataFrame(Xtr).skew().values
    sorted_tr = np.sort(Xtr, axis=0)
    left = np.empty_like(Xte); right = np.empty_like(Xte)
    for j in range(d):
        s = sorted_tr[:, j]
        left[:, j] = np.searchsorted(s, Xte[:, j], side="right") / n
        right[:, j] = (n - np.searchsorted(s, Xte[:, j], side="left")) / n
    eps = 1.0 / (n + 1)
    nl, nr = -np.log(np.clip(left, eps, 1)), -np.log(np.clip(right, eps, 1))
    nskew = np.where(skew < 0, nl, nr)
    return np.maximum.reduce([nl.sum(1), nr.sum(1), nskew.sum(1)])


def fit_gmm(X, k, seed, cov="full"):
    return GaussianMixture(n_components=k, covariance_type=cov, reg_covar=REG_COVAR,
                           n_init=N_INIT, random_state=seed).fit(X)


def run_draw(train, test, feats, seed, full_detail=False):
    tr = stratified_sample(train, SAMPLE_N, seed)
    te = stratified_sample(test, SAMPLE_N, seed)
    Xtr, Xte = tr[feats].values, te[feats].values
    y = (te[LABEL_COL] == STRESS_VALUE).astype(int).values

    bics = {k: fit_gmm(Xtr, k, seed).bic(Xtr) for k in K_RANGE}
    k_best = min(bics, key=bics.get)
    gmm = fit_gmm(Xtr, k_best, seed)
    score = -gmm.score_samples(Xte)
    cut = np.quantile(score, 1 - FLAG_FRAC)
    flag = score >= cut

    iso = IsolationForest(n_estimators=IF_TREES, random_state=seed).fit(Xtr)
    s_if = -iso.score_samples(Xte)
    s_cop = copod_fit_score(Xtr, Xte)
    top = lambda s: s >= np.quantile(s, 1 - FLAG_FRAC)

    res = dict(seed=seed, k_bic=k_best,
               auc_gmm=roc_auc_score(y, score), auc_iforest=roc_auc_score(y, s_if),
               auc_copod=roc_auc_score(y, s_cop),
               overlap_iforest=top(s_if)[flag].mean(), overlap_copod=top(s_cop)[flag].mean(),
               n_flagged=int(flag.sum()))
    if not full_detail:
        return res, None

    detail = {}
    te = te.assign(score=score, flag=flag)
    detail["flag_rates"] = pd.concat(
        [te.groupby(c)["flag"].agg(rows="size", flagged_pct=lambda s: 100 * s.mean())
           .reset_index().rename(columns={c: "group"}).assign(group_type=c)
         for c in [LABEL_COL, INTENSITY_COL, MACHINE_COL] if c in te.columns])
    comp = gmm.predict(Xte)
    comp_rows = []
    for c in range(k_best):
        m = comp == c
        comp_rows.append(dict(component=f"C{c}", mixing_weight_train_pct=100 * gmm.weights_[c],
                              test_rows=int(m.sum()),
                              flag_rate_pct=100 * flag[m].mean() if m.any() else np.nan))
    detail["components"] = pd.DataFrame(comp_rows)
    detail["bic"] = pd.DataFrame({"K": list(bics), "BIC": list(bics.values())})
    detail["cov_sweep"] = pd.DataFrame(
        [dict(covariance=cv, roc_auc=roc_auc_score(
            y, -fit_gmm(Xtr, 4, seed, cv).score_samples(Xte)))
         for cv in ["full", "tied", "diag", "spherical"]])
    detail["k_sweep"] = pd.DataFrame(
        [dict(K=k, roc_auc=roc_auc_score(y, -fit_gmm(Xtr, k, seed).score_samples(Xte)))
         for k in [2, 4, 8, 12, 15]])
    ari = {}
    for c in [LABEL_COL, MACHINE_COL, INTENSITY_COL]:
        if c in te.columns:
            ari[c] = dict(ARI=adjusted_rand_score(te[c], comp),
                          NMI=normalized_mutual_info_score(te[c], comp))
    detail["cluster_vs_labels"] = pd.DataFrame(ari).T.reset_index().rename(columns={"index": "label"})
    detail["scored_test_rows"] = te
    return res, detail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train"); ap.add_argument("--test")
    ap.add_argument("--data"); ap.add_argument("--split-col", default="split")
    ap.add_argument("--train-value", default="train"); ap.add_argument("--test-value", default="test")
    ap.add_argument("--features-file", help="text file, one feature column per line")
    ap.add_argument("--out", default="results_rerun")
    ap.add_argument("--quick", action="store_true", help="main draw only, skip repeat draws")
    a = ap.parse_args()

    if a.train and a.test:
        train, test = pd.read_csv(a.train), pd.read_csv(a.test)
    elif a.data:
        df = pd.read_csv(a.data)
        train, test = df[df[a.split_col] == a.train_value], df[df[a.split_col] == a.test_value]
    else:
        ap.error("give --train and --test, or --data with --split-col")

    explicit = [l.strip() for l in open(a.features_file)] if a.features_file else None
    feats = pick_features(train, explicit)
    print(f"{len(feats)} features; train={len(train)} test={len(test)}")
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "features_used.txt"), "w") as f:
        f.write("\n".join(feats))

    main_res, detail = run_draw(train, test, feats, MAIN_SEED, full_detail=True)
    rows = [main_res]
    if not a.quick:
        rows += [run_draw(train, test, feats, s)[0] for s in REPEAT_SEEDS]
    summ = pd.DataFrame(rows)
    summ.to_csv(os.path.join(a.out, "per_draw_results.csv"), index=False)
    for name, d in detail.items():
        d.to_csv(os.path.join(a.out, f"{name}.csv"), index=False)

    agg = summ[["auc_gmm", "auc_iforest", "auc_copod"]].agg(["mean", "std", "min", "max"]).T
    agg.to_csv(os.path.join(a.out, "detector_comparison_rerun.csv"))
    print(summ.round(3).to_string(index=False)); print(agg.round(3))
    print(f"\nOutputs written to {a.out}/. Compare with results/*.csv from the report.")


if __name__ == "__main__":
    main()
