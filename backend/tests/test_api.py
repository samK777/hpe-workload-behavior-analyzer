import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import containers, optimiser, remediation, safety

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
    assert client.get("/recommendations", params={"scenario": "nope"}).status_code == 422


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
    assert len(t["trials"]) == 20 and t["simulated"] and t["finished"]


def test_trials_while_running(monkeypatch, tmp_path):
    """while a search runs, its trials so far can be read (outcomes, no settings); once it is done, the full rows"""
    monkeypatch.setattr(optimiser, "TRIALS_DIR", tmp_path)
    seen = []

    def progress(done, total):                   # called after each trial, while the search is still running
        t = client.get("/optimise/live-test/trials").json()
        seen.append((done, len(t["trials"]), t["finished"], t["trials"][-1]))

    optimiser.run("cpu_saturation", "medium", "ga", 12, 1, progress, "live-test")
    assert len(seen) >= 12
    for done, count, finished, last in seen:
        assert count == done and not finished
        assert last["trial"] == done and "score" in last and "cpu_cap" not in last
    t = client.get("/optimise/live-test/trials").json()
    assert t["finished"] and len(t["trials"]) == 12 and "cpu_cap" in t["trials"][0]
    assert client.get("/optimise/not-a-job/trials").status_code == 404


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
    assert safety.check_settings(ok)["passed"]
    bad = {**ok, "cpu_cap": 0.0}
    c = safety.check_settings(bad)
    assert not c["passed"] and "cpu_cap" in c["problems"][0]
    for wrong in [{**ok, "workers": 2.5}, {**ok, "cpu_cap": float("nan")}, {k: v for k, v in ok.items() if k != "priority"}]:
        assert not safety.check_settings(wrong)["passed"]


def test_telemetry():
    r = client.get("/telemetry/latest").json()
    assert not r["simulated"] and 0 <= r["stress"]["worst"] <= 1


def test_diagnose_answers_or_says_why():
    assert client.get("/diagnose").status_code in (200, 503)


def test_reports():
    names = client.get("/reports").json()["reports"]
    if names:
        assert client.get(names[0]["url"]).status_code == 200
    assert client.get("/reports/..%2F..%2Fsecret.pdf").status_code == 404


docker = pytest.mark.skipif(not containers.docker_status()["available"], reason="Docker/Colima not running")


@docker
def test_refuses_containers_it_did_not_start():
    cid = containers.docker("run", "-d", "alpine:3.20", "sleep", "60")[:12]
    try:
        r = client.post("/fix/apply", json={"container": cid, "scenario": "cpu_saturation", "severity": "high"})
        assert r.status_code == 403
    finally:
        containers.docker("rm", "-f", cid)


@docker
def test_real_fix_then_rollback_restores_limits(monkeypatch):
    monkeypatch.setattr(config, "AUTO_APPLY", True)
    monkeypatch.setattr(config, "HORIZON", 30.0)
    w = client.post("/workloads", json={"kind": "cpu"}).json()
    cid = w["container"]
    try:
        time.sleep(3)
        before = containers.limits(cid)
        r = client.post("/fix/apply", json={"container": cid, "scenario": "cpu_saturation", "severity": "high"}).json()
        res = wait(r["job_id"], timeout=90)["result"]
        assert res["applied"] and not res["simulated"] and not res["enforce_errors"]
        if res["recovered"]:
            assert containers.limits(cid)["NanoCpus"] > 0          # the cap is in place
            rb = client.post("/fix/rollback", json={"fix_id": res["fix_id"]}).json()
        else:
            rb = res["rollback"]                                     # rolled back automatically
        assert set(rb["restored"].values()) == {"as before the fix"}
        after = containers.limits(cid)
        assert after["NanoCpus"] in (0, before["NanoCpus"], int(containers.host()["cpus"] * 1e9))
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
        assert res["dry_run"] and not res["applied"] and res["would_set"]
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
    w = client.post("/workloads", json={"kind": "network", "intensity": "high"}).json()
    cid = w["container"]
    try:
        time.sleep(3)
        settings = {"cpu_cap": 1.0, "mem_cap": 1.0, "io_cap": 1.0, "net_cap": 0.10, "workers": 4, "priority": 0.5}
        before = containers.measure(cid)["readings"]["network_packets_per_s"]
        r = client.post("/fix/apply", json={"container": cid, "settings": settings}).json()
        assert r["source"] == "given"
        res = wait(r["job_id"], timeout=90)["result"]
        assert "net_cap" in res["enforced"] and not res["enforce_errors"]
        after = res["stress_after"]["readings"]["network_packets_per_s"]
        assert after < before / 3, (before, after)
        if res["recovered"]:
            client.post("/fix/rollback", json={"fix_id": res["fix_id"]})
        assert "tbf" not in containers.tc(cid, "qdisc", "show", "dev", "eth0")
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
    out = _diag.diagnose(row, row[m["features_live"]].fillna(m["sentinel"]))
    assert out["workload_type"] in m["labels"] and 0 <= out["confidence"] <= 1
    assert abs(sum(out["probabilities"].values()) - 1) < 1e-3 and out["severity"] is None


@_needs_models
def test_diagnose_live_endpoint():
    import time as _t
    _feat.sampler.start()
    for _ in range(20):
        r = client.get("/diagnose")
        if r.status_code == 200:
            break
        _t.sleep(1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["workload_type"] in _feat.meta()["labels"] + ["unknown"] and body["simulated"] is False
    assert client.get("/models").json()["random_forest"]["cv_groupkfold3"]["live"]["accuracy_mean"] > 0.5


@_needs_models
def test_gmm_scores_a_dataset_row():
    m = _feat.meta()
    if "gmm" not in m:
        pytest.skip("gmm not trained")
    row = _pd.read_csv(config.V3_CSV, nrows=1, low_memory=False)
    g = _diag.diagnose(row, row[m["features_live"]].fillna(m["sentinel"]))["anomaly"]["gmm"]
    assert g is not None and isinstance(g["flag"], bool) and g["threshold"] == round(m["gmm"]["threshold"], 4)
    assert len(m["gmm"]["features"]) == 46 and not any(f.startswith("gpu_percent") for f in m["gmm"]["features"])


@_needs_models
def test_stages_alarm_and_naming():
    """V3 runs through the staged rules: normal rows stay quiet, stress raises an alarm, steady CPU is not 'bursty'"""
    m = _feat.meta()
    df = _pd.read_csv(config.V3_CSV, low_memory=False)
    rate = {}
    for wl in ["normal", "stress"]:
        run = df[(df.workload_type == wl) & (df.machine == "WIN")]
        run = run[run.run_id == run.run_id.iloc[0]].reset_index(drop=True)
        st, _, _ = _diag.stages(run, run[m["features_live"]].fillna(m["sentinel"]), "WIN")
        rate[wl] = st.alarm.mean()
    assert rate["normal"] < 0.2 < 0.8 < rate["stress"], rate
    st, _, _ = _diag.stages(run.assign(cpu_percent=95.0), run[m["features_live"]].fillna(m["sentinel"]), "WIN")
    assert st.by_cpu_stress.all()


@_needs_models
def test_history_features_use_only_the_past_and_one_run():
    X = _pd.DataFrame({"a_scaled": [1.0, 3.0, 5.0, 100.0], "a_rollmean_scaled": [0.0] * 4})
    h = _feat.history(X, 2, -999.0, groups=[1, 1, 1, 2])
    assert h["a_scaled_hmean"].tolist() == [1.0, 2.0, 4.0, 100.0] and h["a_scaled_hmax"].tolist() == [1.0, 3.0, 5.0, 100.0]
    assert h["a_scaled_hstd"].iloc[3] == -999.0 and "a_rollmean_scaled_hmean" not in h


@_needs_models
def test_no_alarm_means_no_scenario(monkeypatch):
    m = _feat.meta()
    row = _pd.read_csv(config.V3_CSV, nrows=1, low_memory=False)
    X = row[m["features_live"]].fillna(m["sentinel"])
    st, p, labels = _diag.stages(row, X, "WIN")
    monkeypatch.setattr(_diag, "stages", lambda *a: (st.assign(alarm=False, workload_type="stress"), p, labels))
    out = _diag.diagnose(row, X)
    assert out["problem"] is False and out["scenario"] is None and out["workload_type"] == "normal"
    assert out["summary"] == "Nothing looks wrong." and out["root_cause"] is None


@_needs_models
def test_one_second_spike_is_not_a_problem():
    m = _feat.meta()
    df = _pd.read_csv(config.V3_CSV, low_memory=False)
    run = df[(df.workload_type == "normal") & (df.machine == "WIN")]
    run = run[run.run_id == run.run_id.iloc[0]].head(40).reset_index(drop=True)
    X = run[m["features_live"]].fillna(m["sentinel"])
    cpu = _pd.Series([10.0] * 40); cpu[20] = 100.0
    quiet, _, _ = _diag.stages(run.assign(cpu_percent=cpu), X, "WIN")
    cpu[20:] = 100.0
    busy, _, _ = _diag.stages(run.assign(cpu_percent=cpu), X, "WIN")
    assert quiet.by_cpu_stress.sum() <= 3 and busy.alarm.iloc[-1] and busy.by_cpu_stress.iloc[-1]


def test_watcher_opens_on_model_alarm_without_high_stress(monkeypatch):
    from app.services import telemetry, watcher as w_mod
    monkeypatch.setattr(config, "WATCH_CONFIRM", 2)
    monkeypatch.setattr(telemetry, "snapshot", lambda *a, **k: _snap())
    monkeypatch.setattr(w_mod.diagnosis, "ready", lambda: True)
    live = {"problem": True, "alarm_raised_by": ["random_forest"], "workload_type": "disk_intensive", "scenario": "disk_io_heavy"}
    monkeypatch.setattr(w_mod.diagnosis, "diagnose_live", lambda: live)
    w = w_mod.Watcher()
    w.check(); assert w.open_incident is None
    w.check(); assert w.open_incident["scenario"] == "disk_io_heavy"
    live["problem"] = False
    w.check(); assert w.open_incident is None


def test_just_started_cpu_load_is_not_bursty():
    low, high = [10.0], [95.0]
    f = lambda v: _diag._just_started(_pd.Series(v), 20).tolist()[-1]
    assert f(low * 15 + high * 12) and not f(low * 15 + high * 6)          # held 12 s / only 6 s
    assert not f(high * 4 + low * 4 + high * 12)                           # up, down, up = bursty
    assert f(high * 30) and not f(low * 30)


@_needs_models
def test_alarm_is_never_called_normal():
    m = _feat.meta()
    df = _pd.read_csv(config.V3_CSV, low_memory=False)
    run = df[(df.workload_type == "network_intensive") & (df.machine == "WIN")].head(800)
    st, _, _ = _diag.stages(run, run[m["features_live"]].fillna(m["sentinel"]), "WIN")
    assert "normal" not in set(st.workload_type[st.alarm])


def test_network_fault_reports_too_little_traffic(monkeypatch):
    import sys as _s
    from pathlib import Path as _P
    _s.path.insert(0, str(_P(__file__).resolve().parent.parent / "eval"))
    import fault_test as ft
    monkeypatch.setattr(ft, "_open_piece", lambda size: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(ft.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="too little network traffic"):
        ft.network_intensive_real(2)
    with pytest.raises(RuntimeError, match="no internet"):
        ft._network_ready()


@pytest.mark.parametrize("answer,works", [(200, True), (403, False), (None, False)])
def test_the_long_windows_test_first_checks_the_upload(monkeypatch, tmp_path, answer, works):
    import io
    import sys as _s
    import urllib.error
    import urllib.request
    from pathlib import Path as _P
    _s.path.insert(0, str(_P(__file__).resolve().parent.parent / "eval"))
    import fault_test as ft

    class Stored(io.BytesIO):
        status = 200

    def send(req, timeout):
        if answer is None:
            raise OSError("offline")
        if answer != 200:
            raise urllib.error.HTTPError(req.full_url, answer, "refused", {}, io.BytesIO(b"not allowed"))
        return Stored()
    monkeypatch.setattr(urllib.request, "urlopen", send)
    monkeypatch.setattr(ft, "RESULTS", tmp_path)
    monkeypatch.setattr(ft, "SHORT", False)
    monkeypatch.setattr(ft.time, "sleep", lambda s: None)
    assert ft.check_upload() is works
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("broken,reason", [(None, None), ("memory_intensive", "not enough free memory"), ("disk_intensive", "disk is full")])
def test_a_stress_step_that_loses_a_part_is_not_counted_as_done(monkeypatch, tmp_path, broken, reason):
    import errno
    import multiprocessing as mp
    import sys as _s
    from pathlib import Path as _P
    if _s.platform == "win32":
        pytest.skip("needs fork; the Windows check runs the real script")
    _s.path.insert(0, str(_P(__file__).resolve().parent.parent / "eval"))
    import fault_test as ft

    def fail(duration, intensity):
        raise MemoryError if broken == "memory_intensive" else OSError(errno.ENOSPC, "full")
    for part in ["cpu_intensive", "memory_intensive", "disk_intensive", "network_intensive"]:
        ok = lambda duration, intensity: None                                           # noqa: E731
        f = fail if part == broken else ok
        f.__name__ = part
        monkeypatch.setattr(ft.gen, part, f)
    fork = mp.get_context("fork")
    monkeypatch.setattr(ft._Part, "_start_method", "fork", raising=False)
    monkeypatch.setattr(ft._Part, "_Popen", staticmethod(fork.Process._Popen))
    monkeypatch.setattr(ft.gen, "multiprocessing", ft.gen.multiprocessing)              # put back afterwards
    why = tmp_path / "why.txt"
    if broken is None:
        ft._run_generator("stress", 1, "medium", str(why))
        assert not why.exists()
    else:
        with pytest.raises(SystemExit):
            ft._run_generator("stress", 1, "medium", str(why))
        assert why.read_text() == f"the {broken} part stopped early: {reason}"


# ---- the Windows model (app/services/windows_model.py) ----
from app.services import windows_model as _wm

_needs_windows = pytest.mark.skipif(not (_diag.ready() and _diag.load()["windows"]), reason="run train_models.py first")


def _windows_run(laptop="windows_laptop_2"):
    """a recorded laptop with the columns the V3-style features need"""
    from app.core import preprocess as _pp
    raw = _wm.laptops()[laptop]
    return raw.reindex(columns=list(dict.fromkeys([*raw.columns, *_pp.NUMERIC_FEATURE_COLS])))


def test_usual_level_and_inputs_use_only_the_past():
    raw = _windows_run().head(300)
    later = raw.copy()
    later.loc[200:, _wm.LEVELS + _wm.RATES] = 99.0
    assert _wm.usual_level(raw)[:200].equals(_wm.usual_level(later)[:200])
    assert _wm.build(raw, _wm.usual_level(raw))[:200].equals(_wm.build(later, _wm.usual_level(later))[:200])


def test_network_steps_without_visible_traffic_are_not_trained_on():
    for name, seen in [("windows_laptop_1", False), ("windows_laptop_2", True)]:      # laptop 1 ran the old in-laptop step
        _, y, use = _wm.prepare(_wm.laptops()[name])
        assert bool((y[use] == "network_intensive").any()) is seen


@_needs_windows
def test_high_but_usual_memory_is_not_a_problem():
    """the same quiet readings with memory 25 points higher all the time must give the same answer"""
    raw = _windows_run()
    raw = raw[raw.phase == "control"].reset_index(drop=True)
    full = raw.assign(memory_percent=raw.memory_percent + 25)
    for r in (raw, full):
        st, _, _ = _diag.stages(r, _feat.build(r), "WIN", _wm.usual_level(r))
        assert not st.alarm.any(), r.memory_percent.mean()


@_needs_windows
def test_windows_diagnosis_end_to_end():
    raw = _windows_run()
    step = raw[(raw.fault == "network_intensive") & (raw.phase == "fault") & (raw.intensity == "high")]
    r = raw.loc[: step.index[60]]
    usual, X = _wm.usual_level(r), _feat.build(r)
    out = _diag.diagnose(r.tail(60).reset_index(drop=True), X.tail(60).reset_index(drop=True), "WIN",
                         usual.tail(60).reset_index(drop=True), readings=r)
    assert out["problem"] and out["workload_type"] == "network_intensive" and out["scenario"] == "network_flood"
    assert out["summary"].startswith("Something looks wrong: network load (Network download is")
    assert out["alarm_raised_by"] == ["windows_model"] and 0 < out["usual_level"]["memory_percent"] < 100
    old = _diag.diagnose(r.tail(60).reset_index(drop=True), X.tail(60).reset_index(drop=True), "MAC", usual.tail(60))
    assert "usual_level" not in old                                    # macOS keeps the V3 models


def test_watcher_leaves_memory_to_the_windows_model(monkeypatch):
    from app.services import telemetry, watcher as w_mod
    monkeypatch.setattr(telemetry, "snapshot", lambda *a, **k: _snap(mem=84))
    monkeypatch.setattr(w_mod.diagnosis, "ready", lambda: True)
    live = {"problem": False, "alarm_raised_by": [], "usual_level": {"memory_percent": 82.0}}
    monkeypatch.setattr(w_mod.diagnosis, "diagnose_live", lambda: live)
    assert w_mod.Watcher().check()["above_theta"] == []
    del live["usual_level"]                                            # without the Windows model: as before
    assert w_mod.Watcher().check()["above_theta"] == ["memory"]
