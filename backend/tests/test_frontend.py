"""What a frontend relies on: one error shape, CORS, and every documented endpoint answering as documented."""
import re
import time

import pytest
from fastapi.testclient import TestClient

from app import config, jobs
from app.db import store
from app.main import app
from app.services import containers, remediation, safety, watcher as w_mod
from app.services.watcher import Watcher

client = TestClient(app, raise_server_exceptions=False)
docker = pytest.mark.skipif(not containers.docker_status()["available"], reason="Docker/Colima not running")


def paths():
    return {(m.upper(), p) for p, ops in client.get("/openapi.json").json()["paths"].items() for m in ops}


@pytest.mark.parametrize("method,path,body,status,code", [
    ("GET", "/nothing-here", None, 404, "not_found"), ("PATCH", "/health", None, 405, "method_not_allowed"),
    ("GET", "/jobs/abc", None, 404, "not_found"), ("GET", "/fixes/abc", None, 404, "not_found"),
    ("GET", "/incidents/abc", None, 404, "not_found"), ("GET", "/reports/none.pdf", None, 404, "not_found"),
    ("GET", "/optimise/..%2F..%2Fsecret/trials", None, 404, "not_found"), ("GET", "/fixes?limit=0", None, 422, "invalid_input"),
    ("POST", "/optimise", {"scenario": "x"}, 422, "invalid_input"), ("POST", "/optimise", None, 422, "invalid_input"),
    ("POST", "/fix/rollback", {"fix_id": "abc"}, 404, "not_found"), ("PUT", "/fix/mode", {"mode": "fast"}, 422, "invalid_input"),
    ("POST", "/fix/apply", {"container": "--help"}, 422, "invalid_input"), ("POST", "/incidents", {"txt": "typo"}, 422, "invalid_input"),
])
def test_errors_have_one_shape(method, path, body, status, code):
    r = client.request(method, path, json=body)
    e = r.json()["error"]
    assert r.status_code == status and e["code"] == code and e["message"] and set(e) == {"code", "message", "details"}


def test_unexpected_errors_keep_the_shape_and_hide_the_details(monkeypatch):
    monkeypatch.setattr(store, "list", lambda *a, **k: 1 / 0)
    r = client.get("/fixes")
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error" and "division" not in r.text


def test_any_local_frontend_may_call_and_others_may_not():
    ask = lambda origin: client.options("/fix/mode", headers={"Origin": origin, "Access-Control-Request-Method": "PUT"})
    for origin in ["http://localhost:3000", "http://localhost:5173", "http://127.0.0.1:8501"]:
        assert ask(origin).headers["access-control-allow-origin"] == origin
    for origin in ["https://example.com", "http://localhost.example.com", "http://localhost:3000.example.com"]:
        assert "access-control-allow-origin" not in ask(origin).headers


def test_docker_with_windows_containers_is_not_usable(monkeypatch):
    monkeypatch.setattr(containers, "docker", lambda *a, **k: '{"NCPU": 4, "MemTotal": 8, "ServerVersion": "1", "OSType": "windows"}')
    assert "Linux containers" in containers.docker_status()["error"]
    r = client.post("/workloads", json={"kind": "cpu"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "docker_unavailable"


def test_overview_and_options():
    o = client.get("/overview").json()
    assert {"stress", "diagnosis", "open_incident", "recent_fixes", "fix_mode", "not_ready"} <= set(o)
    assert (o["diagnosis"] is None) == ("diagnosis" in o["not_ready"])
    p = client.get("/options").json()
    assert p["scenarios"] == config.SCENARIOS and [s["name"] for s in p["settings"]] == config.KNOBS


def test_history_is_chart_ready():
    from app.services import features
    features.sampler.start()
    time.sleep(3)
    pts = client.get("/telemetry/history?seconds=2").json()["points"]
    assert 1 <= len(pts) <= 2 and isinstance(pts[-1]["cpu_percent"], (int, float)) and "timestamp" in pts[-1]


def test_fix_mode_switches(monkeypatch):
    monkeypatch.setattr(config, "FIX_MODE", "approve")
    monkeypatch.setattr(config, "AUTO_APPLY", False)
    r = client.put("/fix/mode", json={"mode": "auto"}).json()
    assert r["fix_mode"] == "auto" and "dry runs" in r["note"] and client.get("/fix/status").json()["fix_mode"] == "auto"


def test_job_cut_off_by_a_restart_does_not_run_for_ever():
    row = store.insert("jobs", {"kind": "optimise", "status": "running", "params": {}, "simulated": True})
    assert jobs.get(row["id"])["status"] == "failed" and "restarted" in client.get(f"/jobs/{row['id']}").json()["error"]


def test_every_endpoint_is_in_the_guide():
    guide = (config.BACKEND_DIR / "API.md").read_text(encoding="utf-8")
    written = {(m, p) for m, p in re.findall(r"`(GET|POST|PUT|DELETE) (/[^`?\s]*)[^`]*`", guide)}
    assert paths() - written == set(), "missing in API.md"
    assert written - paths() == set(), "in API.md but not in the app"


def _fake_docker(monkeypatch, stress):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True, "cpus": 2, "memory_bytes": 2e9})
    monkeypatch.setattr(containers, "list_workloads", lambda: [{"container": "c1", "state": "running", "kind": "cpu"}])
    s = {"cpu": stress, "memory": 0.0, "disk": 0.0, "network": 0.0, "worst": stress, "worst_resource": "cpu", "readings": {}}
    monkeypatch.setattr(containers, "measure", lambda *a, **k: s)


@pytest.mark.parametrize("mode,step,tries", [("manual", "no fix prepared: fix mode is manual", 0), ("approve", "waiting for approval", 0),
                                             ("auto", "fixing now", 1)])
def test_container_watch_follows_the_fix_mode(monkeypatch, mode, step, tries):
    _fake_docker(monkeypatch, 1.0)
    monkeypatch.setattr(config, "FIX_MODE", mode)
    monkeypatch.setattr(config, "AUTO_APPLY", True)
    started = []
    monkeypatch.setattr(remediation, "start_fix", lambda *a: started.append(a))
    w = Watcher()
    for _ in range(config.WATCH_CONFIRM + 3):
        w.check_containers()
    inc = w.container_incidents["c1"]
    assert inc["scenario"] == "cpu_saturation" and inc["diagnosis"]["next_step"] == step and len(started) == tries      # one try only
    _fake_docker(monkeypatch, 0.0)
    for _ in range(w_mod.SAMPLES):
        w.check_containers()
    assert not w.container_incidents


def test_auto_mode_leaves_a_container_alone_after_a_person_undid_the_fix(monkeypatch):
    _fake_docker(monkeypatch, 1.0)
    monkeypatch.setattr(config, "FIX_MODE", "auto")
    monkeypatch.setattr(remediation, "left_alone", {"c1"})
    monkeypatch.setattr(remediation, "start_fix", lambda *a: pytest.fail("must not fix"))
    w = Watcher()
    for _ in range(config.WATCH_CONFIRM):
        w.check_containers()
    assert w.container_incidents["c1"]["diagnosis"]["next_step"] == "waiting for approval"


def _wait(job_id, timeout=150):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/jobs/{job_id}").json()
        if j["status"] in ("done", "failed"):
            return j
        time.sleep(0.5)
    raise TimeoutError(job_id)


@docker
@pytest.mark.parametrize("kind", ["cpu", "memory", "bursty", "disk", "network", "stress"])
def test_one_click_fix_recovers_and_undoes(monkeypatch, kind):
    """only the container is given: measured, matched, checked, applied, kept, undone"""
    monkeypatch.setattr(config, "AUTO_APPLY", True)
    monkeypatch.setattr(config, "HORIZON", 90.0)
    cid = client.post("/workloads", json={"kind": kind, "intensity": "high"}).json()["container"]
    try:
        time.sleep(6)
        r = client.post("/fix/apply", json={"container": cid})
        assert r.status_code == 202, r.text
        again = None
        for _ in range(60):
            if remediation.is_busy(cid):
                again = client.post("/fix/apply", json={"container": cid, "settings": r.json()["settings"]}).json()["job_id"]
                break
            time.sleep(0.1)
        j = _wait(r.json()["job_id"])
        res = j["result"]
        assert j["status"] == "done" and res["recovered"] and not res["enforce_errors"], (j["error"], res and res["history"][-3:])
        assert again and _wait(again)["status"] == "failed"                  # two fixes never run on one container at once
        rb = client.post("/fix/rollback")
        assert rb.status_code == 200 and set(rb.json()["restored"].values()) == {"as before the fix"}
        assert client.post("/fix/rollback", json={"fix_id": res["fix_id"]}).status_code == 409
        assert client.get(f"/fixes/{res['fix_id']}").json()["status"] == "rolled_back"
        assert containers.peak(cid)["worst"] >= config.THETA                  # the load is back, so the limits are really gone
    finally:
        client.delete(f"/workloads/{cid}")


@docker
def test_memory_is_given_back_instead_of_killing_the_program():
    cid = client.post("/workloads", json={"kind": "memory", "memory_mb": 300}).json()["container"]
    try:
        time.sleep(6)
        assert containers.measure(cid)["readings"]["memory_mb"] > 280
        remediation._memory(cid, 150 * 1024 ** 2)
        time.sleep(1)
        assert containers.running(cid) and containers.measure(cid)["readings"]["memory_mb"] < 160
    finally:
        client.delete(f"/workloads/{cid}")


@docker
def test_quiet_container_needs_no_fix_and_unknown_one_is_not_found():
    cid = client.post("/workloads", json={"kind": "normal"}).json()["container"]
    try:
        r = client.post("/fix/apply", json={"container": cid})
        assert r.status_code == 409 and r.json()["error"]["code"] == "no_problem"
        r = client.post("/fix/apply", json={"container": cid, "scenario": "memory_pressure", "severity": "high"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "needs_review"
    finally:
        client.delete(f"/workloads/{cid}")
    assert client.get("/workloads/doesnotexist/stress").status_code == 404
    assert safety.review("memory_pressure", "high")["approved"] is False


def test_the_kept_scores_belong_to_this_data_and_code():
    import train_models
    assert train_models.Scores().current, "data or code changed: run `python train_models.py` and commit data/scores.json"
