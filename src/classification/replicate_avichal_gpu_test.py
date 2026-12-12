# -*- coding: utf-8 -*-
"""
Reproduces Avichal's 01_workload_classification_xgboost.py pipeline EXACTLY
(same feature set, same GroupKFold CV, same XGBClassifier hyperparameters,
same held-out test split) but runs it twice, varying ONLY how missing GPU
values (Mac rows) are filled:

  Variant "zero"     : df[c].fillna(0)      <- Avichal's original choice
  Variant "sentinel" : df[c].fillna(-999.0) <- the sentinel approach used
                                                in this project's own
                                                preprocess.py / train_classifiers*.py

Everything else is held identical, so any difference in results is
isolated to this one variable.

Usage:
  python replicate_avichal_gpu_test.py ALL_MERGED_PREPROCESSED_V3.csv
"""

import sys
import pandas as pd, numpy as np
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import f1_score, accuracy_score, classification_report
import xgboost as xgb


def run_variant(df_original, gpu_fill_value, variant_name):
    df = df_original.copy()

    gpu_cols = [c for c in df.columns if 'gpu_percent' in c]
    for c in gpu_cols:
        df[c] = df[c].fillna(gpu_fill_value)

    roll_cols = [c for c in df.columns if ('roll_' in c or '_delta' in c) and c not in gpu_cols]
    df[roll_cols] = df.groupby('run_id')[roll_cols].bfill()
    df[roll_cols] = df[roll_cols].fillna(0)

    LEAKY_OR_ID = ['run_id', 'experiment_id', 'workload_id', 'timestamp', 'workload_type',
                   'workload_type_encoded', 'split', 'generator_mechanism', 'gpu_path']
    SCALED_DUP = [c for c in df.columns if c.endswith('_scaled')]
    DROP = set(LEAKY_OR_ID) | set(SCALED_DUP)

    feature_cols = [c for c in df.columns if c not in DROP]
    cat_cols = ['machine', 'intensity']
    feature_cols_final = [c for c in feature_cols if c not in cat_cols]

    df_enc = df.copy()
    df_enc = pd.get_dummies(df_enc, columns=cat_cols, prefix=cat_cols)
    dummy_cols = [c for c in df_enc.columns if c.startswith('machine_')
                  or c.startswith('intensity_low') or c.startswith('intensity_medium')
                  or c.startswith('intensity_high')]
    FEATURES = list(dict.fromkeys(feature_cols_final + dummy_cols))

    le = LabelEncoder()
    df_enc['y'] = le.fit_transform(df_enc['workload_type'])

    train_df = df_enc[df_enc.split == 'train'].reset_index(drop=True)
    test_df = df_enc[df_enc.split == 'test'].reset_index(drop=True)

    X_train, y_train, groups = train_df[FEATURES], train_df['y'], train_df['run_id']
    X_test, y_test = test_df[FEATURES], test_df['y']

    print(f"\n{'='*70}\nVariant: {variant_name} (gpu fillna={gpu_fill_value})\n{'='*70}")
    print("n features:", len(FEATURES), "| Train:", X_train.shape, "| Test:", X_test.shape)

    gkf = GroupKFold(n_splits=3)
    fold_scores = []
    for fold, (tr_idx, val_idx) in enumerate(gkf.split(X_train, y_train, groups)):
        Xtr, Xval = X_train.iloc[tr_idx], X_train.iloc[val_idx]
        ytr, yval = y_train.iloc[tr_idx], y_train.iloc[val_idx]
        assert set(groups.iloc[tr_idx]) & set(groups.iloc[val_idx]) == set()

        model = xgb.XGBClassifier(
            n_estimators=400, max_depth=6, learning_rate=0.08,
            subsample=0.8, colsample_bytree=0.8, tree_method='hist',
            objective='multi:softprob', num_class=len(le.classes_),
            eval_metric='mlogloss', random_state=42, n_jobs=-1
        )
        model.fit(Xtr, ytr)
        preds = model.predict(Xval)
        f1 = f1_score(yval, preds, average='macro')
        acc = accuracy_score(yval, preds)
        fold_scores.append((f1, acc))
        print(f"  Fold {fold}: macro-F1={f1:.4f}, acc={acc:.4f}")

    f1s = [s[0] for s in fold_scores]; accs = [s[1] for s in fold_scores]
    print(f"  CV macro-F1: {np.mean(f1s):.4f} +/- {np.std(f1s):.4f}")
    print(f"  CV accuracy: {np.mean(accs):.4f} +/- {np.std(accs):.4f}")

    final_model = xgb.XGBClassifier(
        n_estimators=400, max_depth=6, learning_rate=0.08,
        subsample=0.8, colsample_bytree=0.8, tree_method='hist',
        objective='multi:softprob', num_class=len(le.classes_),
        eval_metric='mlogloss', random_state=42, n_jobs=-1
    )
    final_model.fit(X_train, y_train)
    test_preds = final_model.predict(X_test)
    test_f1 = f1_score(y_test, test_preds, average='macro')
    test_acc = accuracy_score(y_test, test_preds)
    print(f"\n  Held-out TEST: macro-F1={test_f1:.4f}, accuracy={test_acc:.4f}")
    report = classification_report(y_test, test_preds, target_names=le.classes_,
                                    output_dict=True, digits=3, zero_division=0)
    print(f"  gpu_intensive: precision={report['gpu_intensive']['precision']:.3f}, "
          f"recall={report['gpu_intensive']['recall']:.3f}, f1={report['gpu_intensive']['f1-score']:.3f}")
    print(f"  normal:        precision={report['normal']['precision']:.3f}, "
          f"recall={report['normal']['recall']:.3f}, f1={report['normal']['f1-score']:.3f}")

    return {
        "cv_macro_f1_mean": float(np.mean(f1s)), "cv_macro_f1_std": float(np.std(f1s)),
        "cv_acc_mean": float(np.mean(accs)), "cv_acc_std": float(np.std(accs)),
        "test_macro_f1": test_f1, "test_accuracy": test_acc,
        "gpu_intensive": report['gpu_intensive'], "normal": report['normal'],
        "full_report": report,
    }


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else "ALL_MERGED_PREPROCESSED_V3.csv"
    df = pd.read_csv(in_path, low_memory=False)
    print(f"Loaded {len(df)} rows from {in_path}")

    results = {}
    results["zero_avichal_original"] = run_variant(df, 0.0, "zero (Avichal's original)")
    results["sentinel_neg999"] = run_variant(df, -999.0, "sentinel -999")

    print(f"\n{'='*70}\nSIDE-BY-SIDE COMPARISON\n{'='*70}")
    z, s = results["zero_avichal_original"], results["sentinel_neg999"]
    print(f"{'Metric':30s} {'fillna(0)':>15s} {'sentinel(-999)':>18s}")
    print(f"{'Test accuracy':30s} {z['test_accuracy']:>15.4f} {s['test_accuracy']:>18.4f}")
    print(f"{'Test macro-F1':30s} {z['test_macro_f1']:>15.4f} {s['test_macro_f1']:>18.4f}")
    print(f"{'gpu_intensive precision':30s} {z['gpu_intensive']['precision']:>15.3f} {s['gpu_intensive']['precision']:>18.3f}")
    print(f"{'gpu_intensive recall':30s} {z['gpu_intensive']['recall']:>15.3f} {s['gpu_intensive']['recall']:>18.3f}")
    print(f"{'gpu_intensive f1':30s} {z['gpu_intensive']['f1-score']:>15.3f} {s['gpu_intensive']['f1-score']:>18.3f}")
    print(f"{'normal precision':30s} {z['normal']['precision']:>15.3f} {s['normal']['precision']:>18.3f}")
    print(f"{'normal recall':30s} {z['normal']['recall']:>15.3f} {s['normal']['recall']:>18.3f}")

    import json
    with open("avichal_gpu_fill_comparison.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print("\nSaved: avichal_gpu_fill_comparison.json")


if __name__ == "__main__":
    main()
