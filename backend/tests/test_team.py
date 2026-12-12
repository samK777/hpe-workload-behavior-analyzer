"""The teammates' parts inside the backend: same numbers as their reports, same files as they uploaded."""
import hashlib

import numpy as np
import pandas as pd
import pytest

from app import config
from app.services import diagnosis, features, optimiser, root_cause, safety, team_detectors as td, windows_model

REPO = config.BACKEND_DIR.parent
needs_models = pytest.mark.skipif(not diagnosis.ready(), reason="run train_models.py first")


@pytest.fixture(scope="module")
def v3():
    df = pd.read_csv(config.V3_CSV, low_memory=False)
    return df, df[[c for c in df if c.endswith("_scaled")]]


def test_kmeans_distance_gives_arshitas_numbers(v3):
    df, X = v3
    train = df.split == "train"
    flag = td.score_kmeans_distance(td.fit_kmeans_distance(X, train), X)[2]
    assert round(100 * flag[train].mean(), 2) == 5.02 and round(100 * flag[~train].mean(), 2) == 4.69


def test_cluster_size_gives_eshitas_numbers(v3):
    _, X = v3
    m = td.fit_cluster_size(X.drop(columns="intensity_encoded_scaled"))
    assert td.score_cluster_size(m, X)[2].sum() == 966 and len(m["small"]) == 10


@pytest.mark.skipif(td.hdbscan is None, reason="hdbscan not installed")
def test_hdbscan_gives_ashishs_numbers(v3):
    _, X = v3
    m = td.fit_hdbscan(X)
    assert m["rows_flagged"] == 1074 and m["pca"].n_components_ == 16 and abs(m["cut"] - 0.8591646) < 1e-5
    assert (m["model"].labels_ == -1).sum() == 1183 and len(set(m["model"].labels_)) == 10          # 9 clusters + noise


def test_member_3_rules_give_samriddhis_counts():
    rows = [safety.review(s, v)["checked"] for s in config.SCENARIOS for v in config.SEVERITIES]
    decisions = {src: [c["decision"] for r in rows for c in r if c["source"] == src] for src in safety.SOURCES}
    assert decisions["member2"].count("passed") == 13
    assert decisions["member1"].count("passed") == 11 and decisions["member1"].count("passed with the safer option") == 3


def test_review_falls_back_to_member_1_then_to_a_person():
    assert safety.review("cpu_saturation", "high")["source"] == "member2"
    burst = safety.review("cpu_bursts", "high")                          # Member 2 predicts 76.5%, Member 1's safer choice 100%
    assert burst["source"] == "member1" and burst["predicted_success"] >= 0.8 and safety.check_settings(burst["settings"])["passed"]
    person = safety.review("memory_pressure", "high")
    assert not person["approved"] and person["settings"] is None and person["simulated"]


def test_fix_for_a_measured_stress():
    """table rows fail on a stress the dataset never had; the optimiser then searches, and the result passes the same rules"""
    net = safety.fix_for("network_flood", {"cpu": 0.1, "memory": 0.0, "disk": 0.0, "network": 0.63})
    assert net["approved"] and net["predicted_success"] >= 0.8 and net["settings"]["net_cap"] * 0.63 < config.THETA
    mix = safety.fix_for("multi_resource", {"cpu": 1.0, "memory": 0.0, "disk": 0.9, "network": 0.63})
    assert mix["approved"] and mix["source"] == "search" and safety.check_settings(mix["settings"])["passed"]
    hard = safety.fix_for("memory_pressure", {"cpu": 0.0, "memory": 1.0, "disk": 0.0, "network": 0.0})
    assert not hard["approved"] and hard["settings"] is None and "person" in hard["message"]


def test_scenario_and_severity_from_measurements():
    s = lambda **k: {"cpu": 0.0, "memory": 0.0, "disk": 0.0, "network": 0.0} | k
    assert safety.scenario_of([s()] * 3) is None
    assert safety.scenario_of([s(cpu=1.0)] * 3) == "cpu_saturation"
    assert safety.scenario_of([s(cpu=1.0), s(), s(cpu=1.0)]) == "cpu_bursts"
    assert safety.scenario_of([s(cpu=1.0, disk=0.8)] * 3) == "multi_resource"
    assert safety.nearest_severity("network_flood", s(network=0.95)) == "high"


@needs_models
def test_diagnosis_reports_every_detector():
    m = features.meta()
    row = pd.read_csv(config.V3_CSV, nrows=1, low_memory=False)
    out = diagnosis.diagnose(row, row[m["features_live"]].fillna(m["sentinel"]))["anomaly"]
    for k in td.OWNERS:
        if k != "hdbscan" or td.hdbscan:
            assert isinstance(out[k]["flag"], bool) and np.isfinite(out[k]["score"])


def test_root_cause_names_the_resource():
    raw = windows_model.laptops()["windows_laptop_2"]
    want = {"cpu_intensive": "CPU", "memory_intensive": "Memory", "disk_intensive": "Disk", "network_intensive": "Network"}
    for fault, resource in want.items():
        end = raw[(raw.fault == fault) & (raw.phase == "fault") & (raw.intensity == "high")].index[40]
        out = root_cause.explain(raw.loc[:end])
        assert out["resource"] == resource and out["text"] and out["signals"][0]["direction"] == "higher"
    assert root_cause.explain(raw.head(12)) is None                        # too few readings and nothing to fall back on
    assert root_cause.explain(raw.head(12), root_cause.levels(raw.head(200)))["compared_with"] == "the team's normal recordings"


@pytest.mark.parametrize("name", ["hpe_collector.py", "hpe_workload_generators.py", "preprocess.py", "gmm_anomaly_detection.py",
                                  "member2_config_optimizer.py", "member3_member1_adapter.py", "member3_member2_adapter.py"])
def test_core_files_are_the_teams_own(name):
    """app/core holds unchanged copies; if a teammate updates the original, this says so"""
    originals = [p for d in ("src", "team-submissions") for p in (REPO / d).rglob(name)]
    if not originals:
        pytest.skip("not inside the team repo")
    md5 = lambda p: hashlib.md5(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert md5(config.BACKEND_DIR / "app/core" / name) in {md5(p) for p in originals}


def test_level_is_scale_backwards():
    from app.services import telemetry
    for s in (0.1, 0.3, 0.9):
        out = telemetry.scale(telemetry.level("cpu", s), telemetry.level("memory", s), telemetry.level("disk", s), telemetry.level("network", s))
        assert all(abs(out[r] - s) < 1e-6 for r in telemetry.RESOURCES)
    assert optimiser.load_scenarios()
