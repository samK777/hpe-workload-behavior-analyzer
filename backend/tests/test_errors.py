"""What happens when something breaks: the reason is said in plain words, short problems are tried again, and nothing is left half done."""
import json
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, jobs
from app.db import store
from app.main import app
from app.services import assistant, containers, remediation, telemetry
from app.services.containers import DockerError

client = TestClient(app, raise_server_exceptions=False)
SETTINGS = {"cpu_cap": 0.2, "mem_cap": 1.0, "io_cap": 1.0, "net_cap": 1.0, "workers": 2, "priority": 0.5}
LEVELS = {"cpu": 1.0, "memory": 0.0, "disk": 0.0, "network": 0.0, "worst": 1.0, "worst_resource": "cpu",
          "readings": {"cpu_percent_of_vm": 100, "network_mbps": 0, "network_packets_per_s": 0}}
CALM = {**LEVELS, "cpu": 0.1, "worst": 0.1}


def docker_says(monkeypatch, text, code=1):
    monkeypatch.setattr(containers.shutil, "which", lambda x: "/bin/docker")
    monkeypatch.setattr(containers.time, "sleep", lambda s: None)
    monkeypatch.setattr(containers.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, code, "", text))


@pytest.mark.parametrize("said,reason", [
    ("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?", "not_running"),
    ("failed to connect to the docker API at unix:///x.sock; check if the daemon is running", "not_running"),
    ("error during connect: open //./pipe/docker_engine: The system cannot find the file specified.", "not_running"),
    ("permission denied while trying to connect to the Docker daemon socket at unix:///var/run/docker.sock", "not_allowed")])
def test_docker_trouble_is_said_in_plain_words(monkeypatch, said, reason):
    docker_says(monkeypatch, said)
    for r in (client.post("/workloads", json={"kind": "cpu"}), client.get("/workloads")):
        e = r.json()["error"]
        assert (r.status_code, e["code"], e["details"]) == (503, "docker_unavailable", {"reason": reason})
        assert e["message"] == containers.WHY[reason] and "sock" not in e["message"]


def test_docker_that_is_missing_or_silent(monkeypatch):
    monkeypatch.setattr(containers.shutil, "which", lambda x: None)
    assert containers.docker_status()["reason"] == "not_installed"
    monkeypatch.setattr(containers.shutil, "which", lambda x: "/bin/docker")

    def silent(*a, **k):
        raise subprocess.TimeoutExpired("docker", 1)
    monkeypatch.setattr(containers.subprocess, "run", silent)
    assert containers.docker_status()["reason"] == "no_answer"


def test_a_failed_build_is_tried_again(monkeypatch):
    tries = []
    monkeypatch.setattr(containers.time, "sleep", lambda s: None)

    def build(*a, **k):
        tries.append(a)
        raise DockerError("failed to fetch anonymous token: no such host")
    monkeypatch.setattr(containers, "docker", build)
    with pytest.raises(DockerError) as e:
        containers._build("-t", "x", ".")
    assert len(tries) == 2 and e.value.reason == "build_failed" and "internet" in str(e.value)


def test_both_ways_to_ask_give_the_same_error(monkeypatch):
    def broken(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(store, "list", broken)
    plain = client.post("/ask", json={"text": "what problems were there before?"}).json()["error"]
    live = json.loads(client.post("/ask/live", json={"text": "what problems were there before?"}).text.splitlines()[-1])["error"]
    assert plain == live and plain["code"] == "database_unavailable" and "no route" not in plain["message"]


def test_a_broken_diagnosis_does_not_stop_other_questions(monkeypatch):
    def broken():
        raise RuntimeError("bad model file")
    monkeypatch.setattr(assistant.diagnosis, "ready", lambda: True)
    monkeypatch.setattr(assistant.features.sampler, "running", True)
    monkeypatch.setattr(assistant.diagnosis, "diagnose_live", broken)
    assert client.post("/ask", json={"text": "how much memory is used?"}).json()["answer"]
    e = client.post("/ask", json={"text": "why is my laptop slow?"}).json()["error"]
    assert e["code"] == "internal_error" and "bad model file" not in e["message"]


def test_a_machine_without_disk_or_network_counters(monkeypatch):
    monkeypatch.setattr(telemetry.psutil, "disk_io_counters", lambda: None)
    monkeypatch.setattr(telemetry.psutil, "net_io_counters", lambda: None)
    s = telemetry.snapshot(interval=0.1)
    assert s["disk_read_mbps"] == s["network_mbps"] == 0


def test_a_finished_job_is_never_shown_as_running(monkeypatch):
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    job, save = store.insert("jobs", {"kind": "x", "status": "running", "result": None, "error": None}), store.update
    jobs._mine.add(job["id"])

    def broken(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(store, "update", broken)
    jobs._save(job["id"], {"status": "done", "result": {"ok": 1}})
    assert jobs.get(job["id"])["status"] == "done" and jobs.get(job["id"])["result"] == {"ok": 1}
    monkeypatch.setattr(store, "update", save)


# ------------------------------------------------------------------ a fix while Docker has trouble
@pytest.fixture
def box(monkeypatch):
    monkeypatch.setattr(config, "AUTO_APPLY", True)
    monkeypatch.setattr(config, "MEASURE_EVERY", 0)
    monkeypatch.setattr(containers, "owned", lambda c: {"hpe.kind": "cpu", config.AGENT_LABEL: "1"})
    monkeypatch.setattr(containers, "host", lambda: {"cpus": 4, "memory_bytes": 4e9})
    monkeypatch.setattr(containers, "docker", lambda *a, **k: "c" * 12)
    monkeypatch.setattr(containers, "limits", lambda c: {"NanoCpus": 0, "Memory": 0, "MemorySwap": 0, "CpuShares": 0})
    monkeypatch.setattr(containers, "control", lambda *a: None)
    monkeypatch.setattr(containers, "limit_disk", lambda *a: "")
    monkeypatch.setattr(containers, "unlimit_network", lambda *a: "")
    monkeypatch.setattr(containers, "running", lambda c: True)
    monkeypatch.setattr(containers, "peak", lambda *a: LEVELS)
    monkeypatch.setattr(remediation.time, "sleep", lambda s: None)
    return monkeypatch


def measuring(*answers):
    left = list(answers)

    def measure(*a):
        x = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(x, Exception):
            raise x
        return x
    return measure


def test_one_slow_answer_does_not_undo_a_good_fix(box):
    box.setattr(containers, "measure", measuring(CALM, DockerError(reason="no_answer"), CALM))
    out = remediation.apply_fix("c1", SETTINGS)
    assert out["recovered"] and out["problem"] is None


def test_a_fix_that_cannot_be_measured_is_undone(box):
    box.setattr(containers, "measure", measuring(DockerError(reason="no_answer")))
    out = remediation.apply_fix("c1", SETTINGS)
    assert not out["recovered"] and out["problem"] == containers.WHY["no_answer"]
    assert store.get("fixes", out["fix_id"])["status"] == "rolled_back"


def test_docker_stopping_in_the_middle_is_not_called_undone(box):
    off = DockerError(reason="not_running")
    box.setattr(containers, "measure", measuring(off))

    def gone(*a):
        raise off
    box.setattr(containers, "running", gone)
    owned, calls = containers.owned, []

    def first_time_only(c):
        calls.append(c)
        return owned(c) if len(calls) == 1 else gone()
    box.setattr(containers, "owned", first_time_only)
    out = remediation.apply_fix("c1", SETTINGS)
    assert not out["recovered"] and not out["crashed"] and out["rollback"] is None and out["rollback_error"] == str(off)
    assert store.get("fixes", out["fix_id"])["status"] == "kept"                 # so it can still be undone
    box.setattr(containers, "owned", owned)
    box.setattr(containers, "running", lambda c: True)
    assert set(remediation.rollback(out["fix_id"])["restored"].values()) == {"as before the fix"}


def test_the_test_box_is_prepared_once_docker_is_ready(monkeypatch):
    ready, done = [False, False, True], []
    monkeypatch.setattr(containers.time, "sleep", lambda s: None)
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": ready.pop(0)})
    monkeypatch.setattr(containers, "_image", lambda: done.append("box"))
    monkeypatch.setattr(containers, "_tools", lambda: done.append("tools"))
    containers.prepare()
    assert done == ["box", "tools"] and ready == []
