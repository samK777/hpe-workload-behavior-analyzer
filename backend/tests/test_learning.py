"""Learning from measured fixes: it may only get better, and it never leaves the safe fixes."""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import learning, remediation, safety


def fix(cpu, score, collateral):
    return {"settings": {"cpu_cap": cpu, "mem_cap": 1, "io_cap": 1, "net_cap": 1, "workers": 2, "priority": 0.5}, "predicted": {"score": score, "collateral": collateral}}


USUAL, OTHER, POOR = fix(0.2, 0.15, 0.16), fix(0.25, 0.17, 0.12), fix(0.3, 0.5, 0.05)
SAFE = [POOR, OTHER, USUAL]


@pytest.fixture(autouse=True)
def empty(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LEARNED_FILE", tmp_path / "learned.jsonl")


def run(work, n, problem="cpu_saturation"):
    """n fixes in a row; work: how much the program keeps with each fix, None = it does not work"""
    used = []
    for _ in range(n):
        chosen, _why = learning.choose(problem, SAFE)
        cap = chosen["settings"]["cpu_cap"]
        used.append(cap)
        learning.record(problem, chosen["settings"], work[cap] is not None, work[cap] or 0)
    return used


def test_a_fix_that_really_works_better_takes_over():
    used = run({0.2: 0.3, 0.25: 0.5}, 20)
    assert used[:3] == [0.2] * 3 and used[-5:] == [0.25] * 5
    assert 0.3 not in used                                           # the simulator rates it much worse: never tried
    s = learning.summary()[0]
    assert s["fixes"] == s["worked"] == 20 and s["latest_work_kept"] > s["first_work_kept"]


def test_a_worse_or_equal_fix_never_takes_over():
    assert run({0.2: 0.3, 0.25: None}, 20).count(0.25) == 1           # failed once: not tried again
    assert run({0.2: 0.3, 0.25: 0.32}, 20, "disk_io_heavy").count(0.25) == learning.ENOUGH


def test_it_changes_back_when_things_change():
    run({0.2: 0.3, 0.25: 0.5}, 15)
    used = run({0.2: 0.3, 0.25: None}, 12)
    assert used[0] == 0.25 and used[-3:] == [0.2] * 3


def test_a_broken_or_missing_file_does_no_harm(monkeypatch, tmp_path):
    config.LEARNED_FILE.write_text('{"scenario": "cpu_sat\n[]\n{"seconds": 3}\n')
    assert learning.results() == [] and learning.choose("cpu_saturation", SAFE)[0] is USUAL
    monkeypatch.setattr(config, "LEARNED_FILE", tmp_path / "no" / "folder")
    learning.record("cpu_saturation", USUAL["settings"], True, 0.5)


def test_the_real_choice_uses_it_and_stays_safe():
    stress = {"cpu": 0.0, "memory": 0.0, "disk": 1.0, "network": 0.0}
    first = safety.fix_for("disk_io_heavy", stress)
    for _ in range(learning.ENOUGH):
        learning.record("disk_io_heavy", first["settings"], True, 0.1)
    second = safety.fix_for("disk_io_heavy", stress)
    assert second["settings"] != first["settings"] and "learn" in second["why"]
    assert second["predicted_success"] >= 0.8 and safety.check_settings(second["settings"])["passed"]


def test_only_real_results_of_its_own_choices_count(monkeypatch):
    teaches = lambda **k: remediation._teaches(**{"container": "c", "scenario": "cpu_saturation", "source": "member1",      # noqa: E731
                                                  "recovered": False, "crashed": False, "problem": None} | k)
    assert teaches(recovered=True) and teaches()
    assert not teaches(source="given", recovered=True) and not teaches(scenario=None) and not teaches(problem="Docker is not answering")
    monkeypatch.setattr(remediation.c, "owned", lambda c: {})
    assert teaches(crashed=True)

    def gone(c):
        raise KeyError(c)
    monkeypatch.setattr(remediation.c, "owned", gone)
    assert not teaches(crashed=True)                                 # the person stopped the test


def test_the_kept_work_is_measured_on_the_overloaded_resource():
    disk = lambda v: {"cpu_percent_of_vm": 5, "memory_percent_of_vm": 5, "disk_mbps": v, "network_packets_per_s": 0}                                          # noqa: E731
    assert remediation._work({"worst_resource": "disk", "readings": disk(200)}, [disk(50), disk(30)]) == 0.2
    assert remediation._work({"worst_resource": "disk", "readings": disk(200)}, []) == 0


def test_learning_endpoint():
    learning.record("cpu_saturation", USUAL["settings"], True, 0.5)
    assert TestClient(app).get("/learning").json()["problems"][0]["worked"] == 1
