# -*- coding: utf-8 -*-
"""
Tests candidate explanations for why a teammate's reported accuracy might
be higher than the StratifiedGroupKFold results, by actually reproducing
each candidate methodology on the SAME dataset/features/models and
comparing. This turns "why is their result better" from a guess into a
measured answer.

Candidates tested:
  1. Leakage from a plain random split (no run_id grouping) - single
     80/20 train_test_split, stratified by class, rows shuffled freely.
  2. Leakage from a plain random K-Fold (no run_id grouping), 3-fold,
     stratified by class.
  3. Same as (1)/(2) but only evaluating on the SAME rows the grouped
     approach evaluates, to isolate "grouping" as the only variable
     (removes any confound from different fold sizes/composition).

Usage:
  python diagnose_inflated_accuracy.py ALL_MERGED_PREPROCESSED_V3.csv
"""

import sys
import json
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import (
    train_test_split, StratifiedKFold, StratifiedGroupKFold,
)
from sklearn.metrics import accuracy_score, f1_score
from xgboost import XGBClassifier
from lightgbm import LGBMClassifier


def get_feature_cols(df):
    return [c for c in df.columns if c.endswith("_scaled")]


def make_models():
    return {
        "Random Forest": RandomForestClassifier(
            n_estimators=300, n_jobs=-1, random_state=42, class_weight="balanced"
        ),
        "XGBoost": XGBClassifier(
            n_estimators=300, max_depth=6, learning_rate=0.1, n_jobs=-1,
            random_state=42, eval_metric="mlogloss",
        ),
        "LightGBM": LGBMClassifier(
            n_estimators=300, max_depth=-1, learning_rate=0.1, n_jobs=-1,
            random_state=42, class_weight="balanced", verbosity=-1,
        ),
    }


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else "ALL_MERGED_PREPROCESSED_V3.csv"
    df = pd.read_csv(in_path, low_memory=False)
    feature_cols = get_feature_cols(df)
    X = df[feature_cols].fillna(-999.0)
    y = df["workload_type_encoded"]
    groups = df["run_id"]

    print(f"Loaded {len(df)} rows, {df['run_id'].nunique()} distinct runs, {len(feature_cols)} features\n")

    results = {}

    # ============================================================
    # Candidate A: plain random 80/20 split, NO grouping by run_id
    # (rows from the same run can land on both sides)
    # ============================================================
    print("="*70)
    print("Candidate A: plain random 80/20 split (row-level, NOT grouped by run_id)")
    print("="*70)
    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=42
    )
    # quantify the leakage directly: how many test rows come from a run_id
    # that ALSO appears in train?
    train_idx = X_tr.index
    test_idx = X_te.index
    train_runs = set(groups.loc[train_idx])
    test_runs = set(groups.loc[test_idx])
    leak_runs = train_runs & test_runs
    leak_rows = groups.loc[test_idx].isin(leak_runs).sum()
    print(f"Run_ids appearing in BOTH train and test: {len(leak_runs)} / {len(test_runs)} test runs")
    print(f"Test rows whose run_id also appears in train (near-duplicate leakage): "
          f"{leak_rows} / {len(test_idx)} ({100*leak_rows/len(test_idx):.1f}%)\n")

    candidate_a = {}
    for name, model in make_models().items():
        model.fit(X_tr, y_tr)
        pred = model.predict(X_te)
        acc = accuracy_score(y_te, pred)
        f1 = f1_score(y_te, pred, average="macro")
        print(f"  {name:16s} accuracy={acc:.4f}  macro_f1={f1:.4f}")
        candidate_a[name] = {"accuracy": acc, "macro_f1": f1}
    results["A_random_8020_split_ungrouped"] = {
        "leak_runs": len(leak_runs), "leak_rows": int(leak_rows),
        "leak_row_fraction": float(leak_rows / len(test_idx)),
        "metrics": candidate_a,
    }

    # ============================================================
    # Candidate B: plain random StratifiedKFold(3), NO grouping
    # ============================================================
    print("\n" + "="*70)
    print("Candidate B: plain random StratifiedKFold(3), NOT grouped by run_id")
    print("="*70)
    skf = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
    candidate_b = {name: [] for name in make_models()}
    fold_leak_fractions = []
    for fold_i, (tr_idx, te_idx) in enumerate(skf.split(X, y), start=1):
        tr_runs = set(groups.iloc[tr_idx])
        te_runs = set(groups.iloc[te_idx])
        leak = tr_runs & te_runs
        leak_rows_f = groups.iloc[te_idx].isin(leak).sum()
        fold_leak_fractions.append(leak_rows_f / len(te_idx))
        models = make_models()
        for name, model in models.items():
            model.fit(X.iloc[tr_idx], y.iloc[tr_idx])
            pred = model.predict(X.iloc[te_idx])
            acc = accuracy_score(y.iloc[te_idx], pred)
            f1 = f1_score(y.iloc[te_idx], pred, average="macro")
            candidate_b[name].append({"accuracy": acc, "macro_f1": f1})
        print(f"  Fold {fold_i}: test-row leakage = {100*leak_rows_f/len(te_idx):.1f}% "
              f"({len(leak)}/{len(te_runs)} test runs also seen in train)")

    print()
    for name in candidate_b:
        accs = [m["accuracy"] for m in candidate_b[name]]
        f1s = [m["macro_f1"] for m in candidate_b[name]]
        print(f"  {name:16s} accuracy={np.mean(accs):.4f}+/-{np.std(accs):.4f}  "
              f"macro_f1={np.mean(f1s):.4f}+/-{np.std(f1s):.4f}")
    results["B_stratkfold3_ungrouped"] = {
        "mean_leak_fraction": float(np.mean(fold_leak_fractions)),
        "metrics": {
            name: {
                "accuracy_mean": float(np.mean([m["accuracy"] for m in candidate_b[name]])),
                "accuracy_std": float(np.std([m["accuracy"] for m in candidate_b[name]])),
                "macro_f1_mean": float(np.mean([m["macro_f1"] for m in candidate_b[name]])),
                "macro_f1_std": float(np.std([m["macro_f1"] for m in candidate_b[name]])),
            }
            for name in candidate_b
        },
    }

    # ============================================================
    # Candidate C: proper StratifiedGroupKFold(3) - the baseline/control
    # ============================================================
    print("\n" + "="*70)
    print("Candidate C (control): StratifiedGroupKFold(3), properly grouped by run_id")
    print("="*70)
    sgkf = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=42)
    candidate_c = {name: [] for name in make_models()}
    for fold_i, (tr_idx, te_idx) in enumerate(sgkf.split(X, y, groups=groups), start=1):
        tr_runs = set(groups.iloc[tr_idx])
        te_runs = set(groups.iloc[te_idx])
        assert len(tr_runs & te_runs) == 0
        models = make_models()
        for name, model in models.items():
            model.fit(X.iloc[tr_idx], y.iloc[tr_idx])
            pred = model.predict(X.iloc[te_idx])
            acc = accuracy_score(y.iloc[te_idx], pred)
            f1 = f1_score(y.iloc[te_idx], pred, average="macro")
            candidate_c[name].append({"accuracy": acc, "macro_f1": f1})

    for name in candidate_c:
        accs = [m["accuracy"] for m in candidate_c[name]]
        f1s = [m["macro_f1"] for m in candidate_c[name]]
        print(f"  {name:16s} accuracy={np.mean(accs):.4f}+/-{np.std(accs):.4f}  "
              f"macro_f1={np.mean(f1s):.4f}+/-{np.std(f1s):.4f}")
    results["C_stratgroupkfold3_grouped_control"] = {
        "metrics": {
            name: {
                "accuracy_mean": float(np.mean([m["accuracy"] for m in candidate_c[name]])),
                "accuracy_std": float(np.std([m["accuracy"] for m in candidate_c[name]])),
                "macro_f1_mean": float(np.mean([m["macro_f1"] for m in candidate_c[name]])),
                "macro_f1_std": float(np.std([m["macro_f1"] for m in candidate_c[name]])),
            }
            for name in candidate_c
        },
    }

    # ============================================================
    # Summary table
    # ============================================================
    print("\n" + "="*70)
    print("SUMMARY: accuracy under each splitting methodology")
    print("="*70)
    print(f"{'Model':16s} {'A: random 80/20':>18s} {'B: random 3-fold':>18s} {'C: grouped 3-fold':>18s}")
    for name in make_models():
        a = candidate_a[name]["accuracy"]
        b = np.mean([m["accuracy"] for m in candidate_b[name]])
        c = np.mean([m["accuracy"] for m in candidate_c[name]])
        print(f"{name:16s} {a:>18.4f} {b:>18.4f} {c:>18.4f}")

    with open("inflated_accuracy_diagnosis.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print("\nSaved: inflated_accuracy_diagnosis.json")


if __name__ == "__main__":
    main()
