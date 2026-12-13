"""Builds src/data/research.json from the committed V3.3 result tables.

Run from the repository root:  python frontend/scripts/build_research_data.py
The frontend shows these tables as static research results; nothing here is recomputed.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
HD = ROOT / "results/anomaly-detection/hdbscan-v3.3"
RCA = ROOT / "results/root-cause-analysis/v3.3"
OUT = Path(__file__).resolve().parents[1] / "src/data/research.json"


def rows(df, cols=None, n=None, nd=4):
    df = df[cols] if cols else df
    df = df.head(n) if n else df
    return json.loads(df.round(nd).to_json(orient="records"))


summary = pd.read_csv(HD / "V33_FINAL_EXPERIMENT_SUMMARY.csv").iloc[0].to_dict()
cand = pd.read_csv(RCA / "RCA_V33_Provisional_Cause_Candidates.csv")
cand["candidate_group"] = cand.provisional_rca_candidate.str.split(":").str[0]
top5 = pd.read_csv(RCA / "RCA_V33_Top5_Features_Per_Anomaly.csv")
hc = cand[cand.high_confidence_anomaly == 1].sort_values("anomaly_score", ascending=False).head(120)
feat = top5[top5.row_index.isin(hc.row_index)][["row_index", "feature_family", "feature", "raw_value", "baseline_median",
                                                  "signed_robust_deviation", "feature_rank", "baseline_level", "baseline_n", "hdbscan_cluster", "intensity"]]
episodes = pd.read_csv(RCA / "RCA_V33_Anomaly_Episodes.csv").sort_values("max_anomaly_score", ascending=False)

data = {
    "source": "results/anomaly-detection/hdbscan-v3.3 and results/root-cause-analysis/v3.3 (V3.3, committed tables)",
    "summary": {k: (v.item() if hasattr(v, "item") else v) for k, v in summary.items()},
    "by_workload": rows(pd.read_csv(HD / "V33_Anomaly_By_Workload.csv")),
    "by_machine_workload": rows(pd.read_csv(RCA / "RCA_V33_Machine_Workload_Summary.csv")),
    "clusters": rows(pd.read_csv(HD / "V33_HDBSCAN_Cluster_Profile.csv"),
                     ["cluster", "count", "mean_score", "anomalies", "high_confidence", "anomaly_rate_pct"]),
    "pca": rows(pd.read_csv(HD / "V33_PCA_Results.csv")),
    "quality_checks": rows(pd.read_csv(HD / "V33_Model_Quality_Checks.csv")),
    "group_validation": rows(pd.read_csv(HD / "V33_Group_Aware_Validation_Summary.csv")),
    "threshold_comparison": rows(pd.read_csv(HD / "V33_Anomaly_Threshold_Comparison.csv")),
    "family_attribution": rows(pd.read_csv(RCA / "RCA_V33_Family_Attribution_Summary.csv")),
    "candidate_mix": cand.candidate_group.value_counts().rename_axis("candidate").reset_index(name="count").to_dict("records"),
    "evidence_mix": cand.evidence_confidence.value_counts().rename_axis("evidence").reset_index(name="count").to_dict("records"),
    "machine_mix": cand.machine.value_counts().rename_axis("machine").reset_index(name="count").to_dict("records"),
    "high_confidence": rows(hc, ["row_index", "run_id", "workload_id", "workload_type", "machine", "timestamp", "anomaly_score",
                                 "provisional_rca_candidate", "evidence_confidence"]),
    "features": rows(feat),
    "episodes": rows(episodes, ["event_id", "workload_id", "workload_type", "machine", "intensity", "start_timestamp",
                                "anomalous_samples", "span_seconds", "max_anomaly_score", "high_confidence_samples", "top_rca_candidate",
                                "cpu_percent_before_median", "cpu_percent_during_median", "cpu_percent_after_median",
                                "memory_percent_before_median", "memory_percent_during_median", "memory_percent_after_median",
                                "disk_write_mbps_before_median", "disk_write_mbps_during_median", "disk_write_mbps_after_median",
                                "network_rx_mbps_before_median", "network_rx_mbps_during_median", "network_rx_mbps_after_median"], n=80),
    "caveat": cand.note.iloc[0],
}
OUT.write_text(json.dumps(data, separators=(",", ":")))
(OUT.parent / "research-summary.json").write_text(json.dumps(data["summary"], separators=(",", ":")))
print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")
