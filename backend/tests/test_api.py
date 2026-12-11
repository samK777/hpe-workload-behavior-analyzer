import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import optimiser, remediation

client = TestClient(app)


def wait(job_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/jobs/{job_id}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.2)
    raise TimeoutError(job_id)


def test_health():
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["dataset_found"]


def test_scenarios_match_the_full_study():
    """the cached stress levels must equal the ones in recommended_settings.csv (same dataset, same code)"""
    scen, _ = optimiser.load_scenarios()
    rec = pd.read_csv(config.RECOMMENDED_CSV)
    m = scen.merge(rec, on=["scenario", "severity"], suffixes=("", "_rec"))
    assert len(m) == 18
    for c in ["p_cpu", "p_memory", "p_disk", "p_network"]:
        assert (m[c].round(3) - m[f"{c}_rec"]).abs().max() < 1e-6


def test_recommendations():
    r = client.get("/recommendations", params={"scenario": "memory_pressure", "severity": "high"}).json()
    row = r["recommendations"][0]
    assert r["simulated"] and set(row["settings"]) == set(config.KNOBS)
    assert client.get("/recommendations", params={"scenario": "nope"}).status_code == 404


@pytest.mark.parametrize("method", ["random", "bo", "ga"])
def test_optimise_job(method):
    r = client.post("/optimise", json={"scenario": "cpu_saturation", "severity": "medium", "method": method,
                                       "budget": 20, "seed": 1})
    assert r.status_code == 202
    j = wait(r.json()["job_id"])
    assert j["status"] == "done", j.get("error")
    res = j["result"]
    assert res["simulated"] and res["all_within_safe_range"]
    for k, lo, hi in zip(config.KNOBS, config.LO, config.HI):
        assert lo <= res["best_settings"][k] <= hi
    t = client.get(f"/optimise/{j['id']}/trials").json()
    assert len(t["trials"]) == 20 and t["simulated"]


def test_optimise_is_reproducible():
    a = optimiser.run("disk_io_heavy", "high", "bo", 15, 3)
    b = optimiser.run("disk_io_heavy", "high", "bo", 15, 3)
    assert a["best_settings"] == b["best_settings"]


def test_bad_requests():
    assert client.post("/optimise", json={"scenario": "x", "severity": "high"}).status_code == 422
    assert client.post("/optimise", json={"scenario": "cpu_saturation", "severity": "high", "budget": 9999}).status_code == 422
    assert client.get("/jobs/does-not-exist").status_code == 404


def test_safety_check():
    ok = {"cpu_cap": 0.5, "mem_cap": 0.5, "io_cap": 1, "net_cap": 1, "workers": 4, "priority": 0.5}
    assert remediation.safety_check(ok)["passed"]
    bad = {**ok, "cpu_cap": 0.0}
    c = remediation.safety_check(bad)
    assert not c["passed"] and "cpu_cap" in c["problems"][0]
    r = client.post("/fix/apply", json={"container": "x", "settings": bad})
    assert r.status_code == 422


def test_telemetry():
    r = client.get("/telemetry/latest").json()
    assert not r["simulated"] and 0 <= r["stress"]["worst"] <= 1


def test_diagnose_answers_or_says_why():
    assert client.post("/diagnose").status_code in (200, 503)


def test_reports():
    names = client.get("/reports").json()["reports"]
    if names:
        assert client.get(f"/reports/{names[0]}").status_code == 200
    assert client.get("/reports/..%2F..%2Fsecret.pdf").status_code == 404


docker = pytest.mark.skipif(not remediation.docker_status()["available"], reason="Docker/Colima not running")


@docker
def test_refuses_containers_it_did_not_start():
    cid = remediation._docker("run", "-d", "alpine:3.20", "sleep", "60")[:12]
    try:
        r = client.post("/fix/apply", json={"container": cid, "scenario": "cpu_saturation", "severity": "high"})
        assert r.status_code == 403
    finally:
        remediation._docker("rm", "-f", cid)


@docker
def test_real_fix_then_rollback_restores_limits(monkeypatch):
    monkeypatch.setattr(config, "AUTO_APPLY", True)
    monkeypatch.setattr(config, "HORIZON", 30.0)
    w = client.post("/workloads", json={"kind": "cpu"}).json()
    cid = w["container"]
    try:
        time.sleep(3)
        before = remediation._limits(cid)
        r = client.post("/fix/apply", json={"container": cid, "scenario": "cpu_saturation", "severity": "high"}).json()
        res = wait(r["job_id"], timeout=90)["result"]
        assert res["applied"] and not res["simulated"] and not res["enforce_errors"]
        if res["recovered"]:
            assert remediation._limits(cid)["NanoCpus"] > 0          # the cap is in place
            rb = client.post("/fix/rollback", json={"fix_id": res["fix_id"]}).json()
        else:
            rb = res["rollback"]                                     # rolled back automatically
        assert not any(str(v).startswith("failed") for v in rb["restored"].values())
        after = remediation._limits(cid)
        assert after["NanoCpus"] in (0, before["NanoCpus"], int(remediation._host()["cpus"] * 1e9))
    finally:
        client.delete(f"/workloads/{cid}")


@docker
def test_fix_dry_run_by_default(monkeypatch):
    monkeypatch.setattr(config, "AUTO_APPLY", False)
    w = client.post("/workloads", json={"kind": "cpu"}).json()
    try:
        r = client.post("/fix/apply", json={"container": w["container"], "scenario": "cpu_saturation",
                                            "severity": "high"}).json()
        res = wait(r["job_id"])["result"]
        assert res["dry_run"] and not res["applied"] and res["would_run"]
    finally:
        client.delete(f"/workloads/{w['container']}")


def _snap(cpu=5, mem=30, disk=0, pkts=10):
    return {"cpu_percent": cpu, "memory_percent": mem, "disk_read_mbps": disk, "disk_write_mbps": 0,
            "network_packets_per_s": pkts}


def test_watcher_flags_stress_only():
    from app.services.watcher import Watcher
    w = Watcher()
    assert w.check(_snap())["above_theta"] == []
    last = w.check(_snap(cpu=100))
    assert last["above_theta"] == ["cpu"] and "scenario" not in last


def test_watcher_opens_one_incident_after_confirm(monkeypatch):
    from app.services.watcher import Watcher
    monkeypatch.setattr(config, "WATCH_CONFIRM", 2)
    w = Watcher()
    w.check(_snap(cpu=100))
    assert w.open_incident is None
    w.check(_snap(cpu=100))
    inc = w.open_incident
    assert inc and inc["source"] == "auto" and inc["scenario"] is None
    assert inc["diagnosis"]["models"] == "pending"
    w.check(_snap(cpu=100))
    assert w.open_incident["id"] == inc["id"]          # no duplicate while still high
    w.check(_snap())
    assert w.open_incident is None


def test_report_incident():
    r = client.post("/incidents", json={"source": "chat", "text": "laptop is slow"})
    assert r.status_code == 201 and r.json()["diagnosis"]["user_text"] == "laptop is slow"


@docker
def test_network_cap_applied_and_removed(monkeypatch):
    monkeypatch.setattr(config, "AUTO_APPLY", True)
    monkeypatch.setattr(config, "HORIZON", 20.0)
    w = client.post("/workloads", json={"kind": "network"}).json()
    cid = w["container"]
    try:
        time.sleep(3)
        settings = {"cpu_cap": 1.0, "mem_cap": 1.0, "io_cap": 1.0, "net_cap": 0.10, "workers": 4, "priority": 0.5}
        before = remediation.measure(cid)["readings"]["network_packets_per_s"]
        r = client.post("/fix/apply", json={"container": cid, "settings": settings}).json()
        res = wait(r["job_id"], timeout=90)["result"]
        assert "net_cap" in res["enforced"] and not res["enforce_errors"]
        after = res["stress_after"]["readings"]["network_packets_per_s"]
        assert after < before / 3, (before, after)
        if res["recovered"]:
            client.post("/fix/rollback", json={"fix_id": res["fix_id"]})
        assert "tbf" not in remediation._tc(cid, "qdisc", "show", "dev", "eth0")
    finally:
        client.delete(f"/workloads/{cid}")


# ---- saved models (train_models.py) ----
import pandas as _pd
from app.services import diagnosis as _diag, features as _feat

_needs_models = pytest.mark.skipif(not _diag.ready(), reason="run train_models.py first")


@_needs_models
def test_live_features_match_training_columns():
    m = _feat.meta()
    rows = _pd.read_csv(config.V3_CSV, nrows=400, low_memory=False)
    run = rows[rows.run_id == rows.run_id.iloc[0]]
    from app.core import preprocess as _pp
    raw = run[_pp.NUMERIC_FEATURE_COLS]                      # only what the collector itself records
    built = _feat.build(raw, m)
    assert list(built.columns) == m["features_live"]
    expected = run[m["features_live"]].fillna(m["sentinel"]).reset_index(drop=True)
    assert (built.reset_index(drop=True) - expected).abs().max().max() < 1e-4   # same numbers (rolling-std float noise ~1e-6) as the dataset


@_needs_models
def test_diagnose_dataset_row_matches_model():
    m = _feat.meta()
    row = _pd.read_csv(config.V3_CSV, nrows=1, low_memory=False)
    out = _diag.diagnose_features(row[m["features_live"]].fillna(m["sentinel"]))
    assert out["workload_type"] in m["labels"] and 0 <= out["confidence"] <= 1
    assert abs(sum(out["probabilities"].values()) - 1) < 1e-3 and out["severity"] is None


@_needs_models
def test_diagnose_live_endpoint():
    import time as _t
    _feat.sampler.start()
    for _ in range(20):
        r = client.post("/diagnose")
        if r.status_code == 200:
            break
        _t.sleep(1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["workload_type"] in _feat.meta()["labels"] and body["simulated"] is False
    assert client.get("/models").json()["random_forest"]["cv_groupkfold3"]["live"]["accuracy_mean"] > 0.5


@_needs_models
def test_gmm_scores_a_dataset_row():
    m = _feat.meta()
    if "gmm" not in m:
        pytest.skip("gmm not trained")
    row = _pd.read_csv(config.V3_CSV, nrows=1, low_memory=False)
    g = _diag.diagnose_features(row[m["features_live"]].fillna(m["sentinel"]))["anomaly"]["gmm"]
    assert g is not None and isinstance(g["flag"], bool) and g["threshold"] == round(m["gmm"]["threshold"], 4)
    assert len(m["gmm"]["features"]) == 46 and not any(f.startswith("gpu_percent") for f in m["gmm"]["features"])
