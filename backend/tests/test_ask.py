"""Typed questions: what is understood, what is answered, and that asking never changes anything."""
import os
import re
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import store
from app.main import app
from app.services import assistant, containers, docker_setup, language, texts, translator

client = TestClient(app)
BOX = {"container": "aaaaaaaaaaaa", "status": "Up 5 seconds", "kind": "cpu"}


@pytest.fixture(autouse=True)
def no_translator(monkeypatch):
    """the project must work without Qwen; the tests that need it fake it"""
    monkeypatch.setattr(translator, "model", lambda: None)


def ask(text):
    r = client.post("/ask", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_language_model_scores_on_sentences_it_never_saw():
    _, s = language.train()
    assert s["check_accuracy"] >= 0.85 and s["check_hindi"][0] >= 0.85 * s["check_hindi"][1] and len(s["meanings"]) == len(assistant.DO)


@pytest.mark.parametrize("text,spoken", [
    ("why is my laptop slow", "English"), ("मेरा लैपटॉप धीमा क्यों है", "Hindi"), ("mera laptop slow kyun hai", "Hinglish"),
    ("என் கணினி மெதுவாக உள்ளது", None), ("pourquoi mon ordinateur est lent", None), ("warum ist mein computer so langsam", None)])
def test_language_is_recognised(text, spoken):
    assert language.spoken(text) == spoken


@pytest.mark.parametrize("text,intent,part", [
    ("why is my laptop so slow?", "problem", None), ("how full is the memory", "readings", "memory"), ("which app uses the most cpu", "programs", "cpu"),
    ("what does swap mean", "explain", "memory"), ("cpu kitna use ho raha hai", "readings", "cpu"), ("मेमोरी कौन ले रहा है", "programs", "memory")])
def test_questions_are_answered_without_a_translator(text, intent, part):
    a = ask(text)
    assert a["understood"]["intent"] == intent and a["understood"]["resource"] == part and a["answer"] and a["actions"] == []


def test_a_problem_without_a_clear_reading_is_still_answered(monkeypatch):
    signal = {"metric": "cpu_percent", "resource": "CPU", "name": "CPU use", "value": 31.0, "unit": "%", "usual": 30.0}
    monkeypatch.setattr(assistant.diagnosis, "ready", lambda: True)
    monkeypatch.setattr(assistant.features.sampler, "start", lambda: None)
    monkeypatch.setattr(assistant.diagnosis, "diagnose_live", lambda: {
        "problem": True, "workload_type": "memory_intensive", "confidence": 0.6, "alarming_seconds": "8 of 10",
        "root_cause": {"resource": None, "text": "no single reading stands out", "signals": [signal]}})
    a = ask("why is my laptop so slow?")
    assert a["understood"]["intent"] == "problem" and a["answer"] and "CPU use" not in a["answer"]


def programs(*rows):
    return lambda n=5: [{"pid": pid, "name": name, "cpu_percent": cpu, "memory_percent": mem} for pid, name, cpu, mem in rows]


def test_only_a_program_worth_closing_is_named(monkeypatch):
    monkeypatch.setattr(assistant.diagnosis, "ready", lambda: True)
    monkeypatch.setattr(assistant.features.sampler, "start", lambda: None)
    found = {"problem": True, "workload_type": "bursty", "confidence": 0.37, "alarming_seconds": "8 of 10", "root_cause": None}
    monkeypatch.setattr(assistant.diagnosis, "diagnose_live", lambda: found)
    monkeypatch.setattr(assistant.telemetry, "stress", lambda snap: {"cpu": 0.2, "memory": 0.0, "disk": 0.0, "network": 0.0, "worst": 0.2, "worst_resource": "cpu"})
    quiet = programs((os.getpid(), "python", 90, 3), (2, "WindowServer", 60, 2), (3, "ollama", 50, 9), (4, "node", 0.4, 1))
    monkeypatch.setattr(assistant.telemetry, "top_processes", quiet)
    said = ask("why is my laptop slow?")["answer"]
    assert "not sure" in said and "Yes, something is wrong" not in said and "Closing" not in said and "nothing to close" in said
    assert "python" not in ask("which program uses the most cpu?")["answer"]
    assert "closing" not in ask("fix my laptop")["answer"]
    monkeypatch.setattr(assistant.telemetry, "top_processes", programs((os.getpid(), "python", 90, 3), (5, "Chrome Helper (GPU)", 70, 2)))
    assert "Chrome (70% CPU). Closing it may help" in ask("why is my laptop slow?")["answer"]
    found["confidence"] = 0.9
    assert "Yes, something is wrong" in ask("why is my laptop slow?")["answer"]


def test_a_reading_says_from_where_it_is_too_high():
    for text in ("how much memory is used?", "memory is not fine at which level"):
        a = ask(text)
        assert a["understood"]["intent"] == "readings" and "too high from about 76%" in a["answer"]


def test_codespaces_says_whose_computer_it_is(monkeypatch):
    monkeypatch.setattr(config, "LENT", True)
    assert "not your own laptop" in ask("how much memory is used?")["answer"]


def test_every_text_exists_in_three_languages_with_the_same_blanks():
    for key, three in texts.T.items():
        assert len(three) == 3 and (key == "by_qwen" or all(three)), key
        assert len({tuple(sorted(re.findall(r"{\w+}", t))) for t in three}) == 1, key
    assert all(len(meaning) == 3 and all(meaning) for _, meaning in texts.TERMS)


def test_asking_only_offers_buttons_and_changes_nothing(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [BOX])
    for name in ("start_workload", "stop_workload"):
        monkeypatch.setattr(containers, name, lambda *a, **k: pytest.fail("asking changed something"))
    fixes = len(store.list("fixes", limit=200))
    paths = {(m.upper(), p) for p, ops in client.get("/openapi.json").json()["paths"].items() for m in ops}
    for text, kind in [("start a memory test", "start"), ("stop the test", "stop"), ("please fix it", "fix"), ("isko theek karo", "fix")]:
        b = ask(text)["actions"][0]
        assert b["kind"] == kind and (b["method"], re.sub("a{12}", "{container}", b["path"])) in paths
    assert len(store.list("fixes", limit=200)) == fixes


def test_fixing_your_own_programs_is_never_offered(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [])
    assert [b["kind"] for b in ask("fix my laptop")["actions"]] == ["start"]
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": False})
    a = ask("fix my laptop")
    assert all(b["kind"] == "docker" for b in a["actions"]) and "Docker" in a["answer"]


def test_off_topic_and_unknown_languages_get_an_honest_answer():
    a = ask("what is the capital of france")
    assert a["understood"]["intent"] == "other" and a["examples"]
    a = ask("என் கணினி மெதுவாக உள்ளது")
    assert a["understood"]["intent"] is None and "English and Hindi" in a["answer"]


def test_translator_is_only_used_for_words(monkeypatch):
    monkeypatch.setattr(translator, "model", lambda: "qwen2.5:7b")
    monkeypatch.setattr(translator, "read", lambda t: {"language": "Spanish", "english": "what does swap mean", "meaning": "fix"})
    monkeypatch.setattr(translator, "write", lambda t, language: f"[{language}] {t}")
    a = ask("¿qué significa la memoria de intercambio?")
    assert a["understood"]["intent"] == "explain" and a["understood"]["by"] == "our language model"     # ours wins when it is sure
    assert a["language"] == "Spanish" and a["answer"] == f"[Spanish] {a['answer_english']}"


@pytest.mark.parametrize("reply,ok", [("La memoria está al 82%.", True), ("La memoria está al 28%.", False), ("La memoria está llena.", False)])
def test_a_translation_that_changes_a_number_is_refused(monkeypatch, reply, ok):
    monkeypatch.setattr(translator, "_ask", lambda *a, **k: {"translation": reply})
    assert (translator.write("Memory is at 82%.", "Spanish") is not None) == ok


def test_translator_failures_are_quiet(monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("off")
    monkeypatch.setattr(translator, "model", lambda: "qwen2.5:7b")
    monkeypatch.setattr(translator._web, "post", down)
    assert translator.read("hola") is None and translator.write("Hi", "Spanish") is None and translator.explain("x") is None
    monkeypatch.setattr(config, "TRANSLATOR", "off")
    assert translator._find()[0] is None


@pytest.mark.parametrize("body", [{}, {"text": "  "}, {"text": "x" * 501}, {"text": "hi", "run": "ls"}])
def test_bad_questions_are_refused(body):
    assert client.post("/ask", json=body).json()["error"]["code"] == "invalid_input"


def test_live_answer_shows_each_step_then_the_same_answer():
    import json
    r = client.post("/ask/live", json={"text": "mera laptop slow kyun hai"})
    lines = [json.loads(x) for x in r.text.splitlines()]
    steps, last = [x["step"] for x in lines[:-1]], lines[-1]["answer"]
    n = [s["n"] for s in steps]
    assert n[::2] == n[1::2] == list(range(len(n) // 2)) and len(n) >= 6             # each one when it starts and when it is done
    assert steps[0]["result"] is None and steps[1]["result"] and steps[0]["text"] == texts.T["s_understand"][2]
    assert last["steps"] == steps[1::2] and last["understood"]["intent"] == "problem"


def test_live_answer_reports_a_failure_as_a_line(monkeypatch):
    monkeypatch.setattr(assistant, "Moment", lambda *a: 1 / 0)
    r = client.post("/ask/live", json={"text": "hi"})
    assert '"internal_error"' in r.text.splitlines()[-1] and "division" not in r.text


@pytest.mark.parametrize("there,command,says,label", [
    (False, ["winget"], "Shall I install", "Install and start Docker"), (True, None, "Shall I start", "Start Docker"), (False, None, "Install it from https", None)])
def test_without_docker_the_answer_offers_to_get_it(monkeypatch, there, command, says, label):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": False, "reason": "not_running" if there else "not_installed", "error": ""})
    monkeypatch.setattr(docker_setup, "installed", lambda: there)
    monkeypatch.setattr(docker_setup, "installer", lambda: command)
    monkeypatch.setattr(docker_setup, "windows_ready", lambda: True)
    monkeypatch.setattr(docker_setup, "MAC", True)                       # on Linux Docker is a system service, so there it only explains
    monkeypatch.setattr(docker_setup, "set_up", lambda: pytest.fail("asking changed something"))
    for text in ("fix it", "run a cpu test", "stop the test", "undo the fix"):
        a = ask(text)
        assert says in a["answer"] and [b["label"] for b in a["actions"]] == ([label] if label else []), text


def test_docker_is_installed_opened_and_waited_for(monkeypatch):
    done, state = [], {"installed": False, "on": False}
    monkeypatch.setattr(docker_setup, "windows_ready", lambda: True)
    monkeypatch.setattr(docker_setup, "installed", lambda: state["installed"])
    monkeypatch.setattr(docker_setup, "installer", lambda: ["the system's installer"])
    monkeypatch.setattr(docker_setup, "answers", lambda: state["on"])
    monkeypatch.setattr(docker_setup, "turn_on", lambda: done.append("open") or state.update(on=True) or SimpleNamespace(poll=lambda: None))
    monkeypatch.setattr(docker_setup.subprocess, "run", lambda c, **k: done.append(c[0]) or state.update(installed=True))
    assert docker_setup.set_up() == {"installed": True, "ready": True} and done == ["the system's installer", "open"]
    assert docker_setup.set_up() == {"installed": True, "ready": True} and len(done) == 2           # nothing twice
    state.update(on=False)
    monkeypatch.setattr(docker_setup, "turn_on", lambda: SimpleNamespace(poll=lambda: 1))           # it could not be opened: no long wait
    assert docker_setup.set_up() == {"installed": True, "ready": False}
    state.update(installed=False)
    monkeypatch.setattr(docker_setup.subprocess, "run", lambda c, **k: None)                        # refused, or no internet
    assert docker_setup.set_up() == {"installed": False, "ready": False}


@pytest.fixture
def windows(monkeypatch):
    """a Windows computer without the part that Docker runs on, where every step is written down instead of done"""
    state = {"ready": False, "installed": False, "on": False, "restart": False, "allowed": True, "done": []}

    def prepare():
        state["done"].append("windows")
        state["ready"] = state["allowed"]
        return state["allowed"] and state["restart"]

    def install(command, **k):
        state["done"].append("docker")
        state["installed"] = True
    monkeypatch.setattr(docker_setup, "_restart", False)
    monkeypatch.setattr(docker_setup, "windows_ready", lambda: state["ready"])
    monkeypatch.setattr(docker_setup, "_prepare_windows", prepare)
    monkeypatch.setattr(docker_setup, "installed", lambda: state["installed"])
    monkeypatch.setattr(docker_setup, "installer", lambda: ["winget"])
    monkeypatch.setattr(docker_setup, "answers", lambda: state["on"])
    monkeypatch.setattr(docker_setup.subprocess, "run", install)
    monkeypatch.setattr(docker_setup, "_open_after_restart", lambda: state["done"].append("open later"))
    monkeypatch.setattr(docker_setup, "turn_on", lambda: state["done"].append("open") or state.update(on=True) or SimpleNamespace(poll=lambda: None))
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": False, "reason": "not_running" if state["installed"] else "not_installed", "error": ""})
    return state


def test_windows_gets_every_part_in_one_go(windows):
    assert docker_setup.set_up() == {"installed": True, "ready": True} and windows["done"] == ["windows", "docker", "open"]


def test_windows_restarts_once_after_everything_is_installed(windows):
    windows["restart"] = True
    for _ in range(2):                                                  # pressed again before the restart: nothing is done twice
        assert docker_setup.set_up() == {"installed": True, "ready": False, "restart": True}
    assert windows["done"] == ["windows", "docker", "open later", "open later"]
    a = ask("run a cpu test")
    assert "restart once" in a["answer"] and not a["actions"]


def test_windows_without_permission_is_said_and_docker_is_not_opened(windows):
    windows.update(allowed=False, installed=True)
    assert docker_setup.set_up() == {"installed": True, "ready": False, "refused": True} and windows["done"] == ["windows"]
    assert [b["label"] for b in ask("run a cpu test")["actions"]] == ["Install and start Docker"]


def test_asking_while_docker_is_being_prepared(windows):
    with docker_setup._one:
        a = ask("run a cpu test")
        assert "in the background" in a["answer"] and [b["kind"] for b in a["actions"]] == ["docker"]
        assert ask("what is using my memory?")["facts"]


def test_the_check_of_this_computer_gives_an_answer():
    assert docker_setup.windows_ready() in (True, False) and (docker_setup.WINDOWS or docker_setup.windows_ready())


@pytest.mark.skipif(not docker_setup.WINDOWS, reason="needs Windows")
def test_the_windows_steps_are_valid_powershell():
    check = "$e = $null; [void][Management.Automation.Language.Parser]::ParseInput($env:STEPS, [ref]$null, [ref]$e); exit $e.Count"
    assert docker_setup.subprocess.run(["powershell", "-NoProfile", "-Command", check], env={**os.environ, "STEPS": docker_setup.ADD_WSL}).returncode == 0


def test_docker_is_never_installed_without_a_yes(monkeypatch):
    monkeypatch.setattr(docker_setup, "set_up", lambda: pytest.fail("installed without a yes"))
    for body in ({}, {"install": False}, {"install": True, "command": "x"}):
        assert client.post("/docker/start", json=body).status_code == 422


@pytest.mark.parametrize("text,says", [
    ("what do you mean by 0", "0 is the best stress score"), ("why is it 0.00", "0 is the best stress score"), ("what is 0.45", "0.45 is a stress score: high"),
    ("0 ka matlab kya hai", "0 sabse achha"), ("0 का मतलब क्या है", "0 सबसे अच्छा"), ("what do you mean by it worked", "A fix puts limits")])
def test_numbers_and_words_on_the_screen_are_explained(text, says):
    a = ask(text)
    assert says in a["answer"] and a["understood"]["intent"] == "explain"


def test_the_number_of_the_last_fix_is_explained_with_it():
    store.insert("fixes", {"container": "e" * 12, "status": "kept", "recovered": True, "stress_before": 1.0, "stress_after": 0.0, "simulated": False})
    assert "went from 1.00 to 0.00" in ask("what do you mean by 0")["answer"]


@pytest.mark.parametrize("text", ["memory is at 50%", "my disk writes 0 MB", "start 1 cpu test", "0% cpu, why"])
def test_other_numbers_are_not_taken_for_a_score(text):
    assert "stress score" not in ask(text)["answer"]


def test_a_simple_question_reads_nothing_from_the_computer(monkeypatch):
    for name in ("snapshot", "top_processes"):
        monkeypatch.setattr(assistant.telemetry, name, lambda *a, **k: pytest.fail("not needed for this answer"))
    monkeypatch.setattr(assistant.diagnosis, "diagnose_live", lambda *a, **k: pytest.fail("not needed for this answer"))
    for text in ("what is swap", "what do you mean by 0", "hello"):
        assert len(ask(text)["steps"]) == 1
