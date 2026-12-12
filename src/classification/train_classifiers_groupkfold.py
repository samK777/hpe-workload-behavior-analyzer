# -*- coding: utf-8 -*-
"""
Group 3-fold cross-validated workload_type classification on
ALL_MERGED_PREPROCESSED_V3.csv, per the team's agreed protocol (Ashish):
GroupKFold on run_id, so no run's samples ever split across train/test
within a fold - same leakage-avoidance principle as the single-split
GroupShuffleSplit used earlier in preprocess.py, but rotated 3 ways so the
accuracy numbers aren't a single lucky/unlucky split.

Trains RandomForestClassifier and XGBClassifier per fold, reports:
  - per-fold accuracy, macro/weighted precision/recall/F1, macro ROC-AUC
  - per-fold per-class precision/recall/F1
  - mean +/- std across the 3 folds for every metric above
  - a summed confusion matrix across all 3 folds (every row appears in
    exactly one fold's test set, so this covers the whole dataset once)

Usage:
  python train_classifiers_groupkfold.py ALL_MERGED_PREPROCESSED_V3.csv
"""

import sys
import json
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold
from sklearn.metrics import (
    classification_report, confusion_matrix, accuracy_score,
    roc_auc_score, precision_recall_fscore_support,
)
from sklearn.preprocessing import label_binarize
from xgboost import XGBClassifier

N_SPLITS = 3


def get_feature_cols(df):
    return [c for c in df.columns if c.endswith("_scaled")]


def run_group_kfold(name, model_fn, X, y, groups, label_names, n_splits=N_SPLITS):
    gkf = GroupKFold(n_splits=n_splits)
    fold_metrics = []
    all_true, all_pred = [], []

    print(f"\n{'='*70}\n{name} - GroupKFold({n_splits})\n{'='*70}")

    for fold_i, (train_idx, test_idx) in enumerate(gkf.split(X, y, groups=groups), start=1):
        train_groups = set(groups.iloc[train_idx])
        test_groups = set(groups.iloc[test_idx])
        overlap = train_groups & test_groups
        assert len(overlap) == 0, f"Leakage in fold {fold_i}: {len(overlap)} run_ids in both train and test"

        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]

        model = model_fn()
        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)

        acc = accuracy_score(y_test, y_pred)
        precision, recall, f1, support = precision_recall_fscore_support(
            y_test, y_pred, average="macro", zero_division=0
        )
        precision_w, recall_w, f1_w, _ = precision_recall_fscore_support(
            y_test, y_pred, average="weighted", zero_division=0
        )

        roc_auc = None
        if hasattr(model, "predict_proba"):
            y_proba = model.predict_proba(X_test)
            y_test_bin = label_binarize(y_test, classes=sorted(y.unique()))
            try:
                roc_auc = roc_auc_score(y_test_bin, y_proba, average="macro", multi_class="ovr")
            except ValueError:
                roc_auc = None

        per_class = classification_report(
            y_test, y_pred, target_names=label_names, output_dict=True, zero_division=0
        )

        print(f"\n-- Fold {fold_i} -- (train runs={len(train_groups)}, test runs={len(test_groups)}, "
              f"train rows={len(train_idx)}, test rows={len(test_idx)}, run overlap={len(overlap)})")
        print(f"   Accuracy: {acc:.4f} | Macro P/R/F1: {precision:.4f}/{recall:.4f}/{f1:.4f} | "
              f"Weighted F1: {f1_w:.4f} | Macro ROC-AUC: {roc_auc if roc_auc is None else round(roc_auc,4)}")

        fold_metrics.append({
            "fold": fold_i,
            "accuracy": acc,
            "macro_precision": precision, "macro_recall": recall, "macro_f1": f1,
            "weighted_precision": precision_w, "weighted_recall": recall_w, "weighted_f1": f1_w,
            "macro_roc_auc_ovr": roc_auc,
            "per_class": per_class,
            "n_train_runs": len(train_groups), "n_test_runs": len(test_groups),
            "n_train_rows": len(train_idx), "n_test_rows": len(test_idx),
        })
        all_true.extend(y_test.tolist())
        all_pred.extend(y_pred.tolist())

    accs = [m["accuracy"] for m in fold_metrics]
    macro_f1s = [m["macro_f1"] for m in fold_metrics]
    weighted_f1s = [m["weighted_f1"] for m in fold_metrics]
    roc_aucs = [m["macro_roc_auc_ovr"] for m in fold_metrics if m["macro_roc_auc_ovr"] is not None]

    summary = {
        "accuracy_mean": float(np.mean(accs)), "accuracy_std": float(np.std(accs)),
        "macro_f1_mean": float(np.mean(macro_f1s)), "macro_f1_std": float(np.std(macro_f1s)),
        "weighted_f1_mean": float(np.mean(weighted_f1s)), "weighted_f1_std": float(np.std(weighted_f1s)),
        "macro_roc_auc_mean": float(np.mean(roc_aucs)) if roc_aucs else None,
        "macro_roc_auc_std": float(np.std(roc_aucs)) if roc_aucs else None,
    }

    print(f"\n-- {name}: mean +/- std across {n_splits} folds --")
    print(f"   Accuracy:        {summary['accuracy_mean']:.4f} +/- {summary['accuracy_std']:.4f}")
    print(f"   Macro F1:        {summary['macro_f1_mean']:.4f} +/- {summary['macro_f1_std']:.4f}")
    print(f"   Weighted F1:     {summary['weighted_f1_mean']:.4f} +/- {summary['weighted_f1_std']:.4f}")
    if summary["macro_roc_auc_mean"] is not None:
        print(f"   Macro ROC-AUC:   {summary['macro_roc_auc_mean']:.4f} +/- {summary['macro_roc_auc_std']:.4f}")

    cm = confusion_matrix(all_true, all_pred)
    print(f"\nCombined confusion matrix across all 3 folds (every row tested exactly once):")
    print("labels:", label_names)
    print(cm)

    overall_report = classification_report(all_true, all_pred, target_names=label_names, zero_division=0)
    print("\nOverall classification report (all 3 folds' test predictions pooled):")
    print(overall_report)

    return {
        "fold_metrics": fold_metrics,
        "summary": summary,
        "combined_confusion_matrix": cm.tolist(),
        "combined_classification_report": classification_report(
            all_true, all_pred, target_names=label_names, output_dict=True, zero_division=0
        ),
        "label_order": label_names,
    }


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else "ALL_MERGED_PREPROCESSED_V3.csv"
    df = pd.read_csv(in_path, low_memory=False)
    print(f"Loaded {len(df)} rows, {len(df.columns)} columns from {in_path}")

    feature_cols = get_feature_cols(df)
    print(f"Using {len(feature_cols)} scaled feature columns")
    print(f"Distinct run_id groups: {df['run_id'].nunique()}")

    with open("preprocess_metadata.json") as f:
        meta = json.load(f)
    inv_label_map = {v: k for k, v in meta["label_map"].items()}
    label_names = [inv_label_map[i] for i in sorted(inv_label_map)]

    X = df[feature_cols].fillna(-999.0)  # same sentinel convention as the single-split run
    y = df["workload_type_encoded"]
    groups = df["run_id"]

    results = {}

    results["random_forest"] = run_group_kfold(
        "Random Forest",
        lambda: RandomForestClassifier(n_estimators=300, n_jobs=-1, random_state=42, class_weight="balanced"),
        X, y, groups, label_names,
    )

    results["xgboost"] = run_group_kfold(
        "XGBoost",
        lambda: XGBClassifier(n_estimators=300, max_depth=6, learning_rate=0.1, n_jobs=-1,
                               random_state=42, eval_metric="mlogloss"),
        X, y, groups, label_names,
    )

    with open("model_evaluation_groupkfold_results.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print("\nSaved: model_evaluation_groupkfold_results.json")


if __name__ == "__main__":
    main()
