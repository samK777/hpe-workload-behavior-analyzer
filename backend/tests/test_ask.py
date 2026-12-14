"""Typed questions: what is understood, what is answered, and that asking never changes anything."""
import os
import re
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import store
from app.main import app
from app.services import assistant, containers, docker_setup, language, online, texts

client = TestClient(app)
READY = online.ready
BOX = {"container": "aaaaaaaaaaaa", "status": "Up 5 seconds", "kind": "cpu"}


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    """the project must work without the online AI; the tests that need it fake it"""
    monkeypatch.setattr(online, "ready", lambda: False)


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
def test_questions_are_answered_without_the_internet(text, intent, part):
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
    quiet = programs((os.getpid(), "python", 90, 3), (2, "WindowServer", 60, 2), (4, "node", 0.4, 1))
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
        assert len(three) == 3 and all(three), key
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


@pytest.mark.parametrize("text", ["no fix memory", "not cpu, fix memory", "fix my ram", "memory theek karo"])
def test_the_named_part_is_never_swapped_for_another_test(monkeypatch, text):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [BOX])                  # only a CPU test is running
    a = ask(text)
    assert [(b["kind"], b["body"]["kind"]) for b in a["actions"]] == [("start", "memory")] and all("emory" in f["value"] for f in a["facts"])


def test_stopping_a_test_that_is_not_there_says_so(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [BOX])
    a = ask("stop the memory test")
    assert a["answer"].startswith("No memory test is running") and [b["label"] for b in a["actions"]] == ["Stop the CPU test"]


def test_a_fixed_test_is_not_fixed_again(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [{**BOX, "container": "f" * 12}])
    assert [b["kind"] for b in ask("fix it")["actions"]] == ["fix"]
    store.insert("fixes", {"container": "f" * 12, "status": "kept", "recovered": True, "stress_before": 1.0, "stress_after": 0.2, "simulated": False})
    a = ask("fix it")
    assert "already fixed" in a["answer"] and [b["kind"] for b in a["actions"]] == ["undo", "stop"]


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
    assert a["understood"]["intent"] is None and "online AI cannot be reached" in a["answer"]


def test_a_question_in_another_language_gets_its_answer_and_our_button(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [])
    groq(monkeypatch, answer="Voici le test.", meaning="start_load", kind="disk", language="French")
    a = ask("Lance le test du disque s'il te plait")
    assert (a["answer"], a["language"], a["answered_by"]) == ("Voici le test.", "French", "groq")
    assert [(b["kind"], b["body"]["kind"]) for b in a["actions"]] == [("start", "disk")]


@pytest.mark.parametrize("status,text", [(429, "free limit"), (503, "no answer right now"), (None, "cannot be reached")])
def test_a_failing_online_ai_is_quiet_and_not_asked_again_at_once(monkeypatch, status, text):
    calls = []

    def post(url, **k):
        calls.append(url)
        if status is None:
            raise httpx.ConnectError("off")
        return httpx.Response(status, json={}, request=httpx.Request("POST", url))
    monkeypatch.setattr(online, "ready", READY)
    monkeypatch.setattr(online._web, "post", post)
    monkeypatch.setattr(online, "_seen", {"until": time.time() + 99, "ready": True, "model": "m", "note": None})
    a = ask("tell me a joke")
    assert a["answered_by"] == "fallback" and a["answer"] and len(calls) == 1
    assert ask("tell me a joke")["answered_by"] == "fallback" and len(calls) == 1
    assert online.status()["active"] is False and text in online.status()["note"]


def test_the_online_ai_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(online, "ready", READY)
    monkeypatch.setattr(online, "_seen", {"until": 0.0, "ready": True, "model": "m", "note": None})
    monkeypatch.setattr(config, "ONLINE_AI", False)
    monkeypatch.setattr(online._web, "get", lambda *a, **k: pytest.fail("nothing may be sent"))
    assert online.ready() is False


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
    assert steps[0]["result"] is None and steps[1]["result"] and steps[0]["text"] == "Aapka sawaal padh raha hoon: “mera laptop slow kyun hai”"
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
        if command != ["winget"]:                                       # another part of the app, reading the computer in the background
            return SimpleNamespace(returncode=1, stdout="", stderr="")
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


def groq(monkeypatch, answer="That should work.", meaning="question", kind="none", about_computer=False, language="English"):
    """the online AI is there and writes this; returns what was sent to it"""
    sent = []

    def post(url, json):
        sent.append(json)
        return httpx.Response(200, request=httpx.Request("POST", url), json={"answer": answer, "meaning": meaning, "kind": kind, "about_computer": about_computer, "language": language})
    monkeypatch.setattr(online, "ready", lambda: True)
    monkeypatch.setattr(online._web, "post", post)
    return sent


@pytest.mark.parametrize("text", ["can i open photoshop and chrome together", "should i buy more ram", "what is an ssd", "how many open tabs do i have"])
def test_any_other_question_is_answered_by_groq_from_the_facts(monkeypatch, text):
    sent = groq(monkeypatch)
    a = ask(text)
    assert a["answer"] == "That should work." and a["answered_by"] == "groq"
    assert "Right now: cpu" in sent[0]["facts"] and "Programs using the most memory" in sent[0]["facts"] and sent[0]["question"] == text


def test_groq_gets_our_checked_answer_and_the_buttons(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [])
    sent = groq(monkeypatch, answer="Press Start a disk test.")
    a = ask("start a disk test")
    assert a["answered_by"] == "groq" and [b["label"] for b in a["actions"]] == ["Start a disk test"]
    assert "I can start a disk test" in sent[0]["facts"] and "BUTTONS SHOWN UNDER THE ANSWER: Start a disk test" in sent[0]["facts"]
    ask("what is swap")
    assert "Swap is disk space" in sent[1]["facts"] and "Right now: cpu" not in sent[1]["facts"]       # nothing is read for it
    ask("why is my laptop slow")
    assert "OUR OWN CHECKED ANSWER" in sent[2]["facts"] and "Right now: cpu" in sent[2]["facts"]


def test_a_question_about_a_test_is_answered_and_keeps_its_button(monkeypatch):
    groq(monkeypatch, answer="It takes a minute.")
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [])
    a = ask("what happens when you start a disk test")
    assert a["answer"] == "It takes a minute." and "start" in [b["kind"] for b in a["actions"]]


def test_invented_numbers_about_the_computer_are_left_out(monkeypatch):
    says = "Memory is at 41%. The disk is at 87.5%. There are 2 ways to help."
    groq(monkeypatch, answer=says, about_computer=True)
    assert online.ask("how is it", "memory 41%")["answer"] == "Memory is at 41%. There are 2 ways to help."
    groq(monkeypatch, answer="The disk is at 87.5%.", about_computer=True)
    assert online.ask("how is it", "memory 41%") is None                             # nothing true is left: our own answer is used
    groq(monkeypatch, answer="The moon is 384,400 km away.")
    assert online.ask("how far is the moon", "memory 41%")["answer"] == "The moon is 384,400 km away."


def test_whether_a_program_may_be_closed_is_never_guessed(monkeypatch):
    groq(monkeypatch, answer="Yes, close it.")
    monkeypatch.setattr(assistant.telemetry, "top_processes", lambda n: [{"pid": 1, "name": "WindowServer", "cpu_percent": 5.0, "memory_percent": 1.0},
                                                                         {"pid": 2, "name": "chrome.exe", "cpu_percent": 30.0, "memory_percent": 20.0}])
    assert ask("can i close windowserver")["answer"].startswith("No, WindowServer is a part of the system")
    assert ask("is it safe to close chrome")["answer"].startswith("Yes, chrome can be closed")


def test_all_six_tests_are_offered_and_explained(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [])
    assert {b["body"]["kind"] for b in ask("which tests can you run")["actions"]} == set(texts.KINDS)
    for word, kind in (("cpu", "cpu"), ("memory", "memory"), ("disk", "disk"), ("network", "network"), ("bursty", "bursty"), ("mixed", "stress")):
        assert ask(f"what does the {word} test do")["answer"] == texts.KINDS[kind][0]
        assert [b["body"]["kind"] for b in ask(f"start a {word} test")["actions"]] == [kind]


@pytest.mark.parametrize("text,says", [("how much disk space is left", "on your disk is free"), ("how many cores do i have", "cores"), ("how much ram do i have", "GB of memory"),
                                       ("disk mein kitni jagah khaali hai", "khaali hai"), ("do i have a virus", "do not look for viruses")])
def test_questions_about_the_computer_itself(text, says):
    assert says in ask(text)["answer"]


@pytest.mark.parametrize("name", ["Finder", "Dock", "explorer", "RuntimeBroker", "WindowServer"])
def test_parts_of_the_system_stay_open(monkeypatch, name):
    monkeypatch.setattr(assistant.telemetry, "top_processes", programs((7, name, 5, 1)))
    a = ask(f"can I close {name}?")
    assert a["answer"].startswith("No, ") and a["answered_by"] == "own"


def test_a_question_about_harm_is_not_answered_with_what_the_test_does():
    assert "closed box" in ask("will a test harm my files?")["answer"]


@pytest.mark.parametrize("text", ["start a stop-and-go cpu test", "run the stop and go test", "bursty cpu test please"])
def test_the_stop_and_go_test_is_known_by_the_name_on_its_button(monkeypatch, text):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [])
    assert [b["body"]["kind"] for b in ask(text)["actions"]] == ["bursty"]


def test_an_answer_never_claims_that_something_was_done(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "list_workloads", lambda: [])
    groq(monkeypatch, answer="Starting the disk test now.")
    a = ask("start a disk test")
    assert a["answered_by"] == "own" and "Starting" not in a["answer"] and a["answer"].endswith("Press “Start a disk test”.")
    groq(monkeypatch, answer="Press Start a disk test.")
    assert ask("start a disk test")["answered_by"] == "groq"


def test_the_progress_lines_say_what_is_really_done(monkeypatch):
    monkeypatch.setattr(containers, "docker_status", lambda: {"available": True})
    monkeypatch.setattr(containers, "host", lambda: {})
    monkeypatch.setattr(containers, "list_workloads", lambda: [{"container": "a" * 12, "kind": "memory", "status": "Up 1 minute"}])
    sent = groq(monkeypatch)
    lines = {q: [s["text"] for s in ask(q)["steps"]] for q in (
        "how much memory am i using", "which program is using the most cpu", "start a disk test", "stop the memory test", "undo the fix", "how much battery is left", "tell me a joke")}
    assert lines["how much memory am i using"][1:] == ["Measuring how busy the memory is", "Groq is putting my answer into plain words"]
    assert lines["which program is using the most cpu"][1] == "Finding the programs that use the most CPU"
    assert lines["start a disk test"][1] == "Checking that Docker is ready for a test"
    assert lines["stop the memory test"][1] == "Looking for a running memory test"
    assert lines["undo the fix"][1] == "Looking for a fix that can be undone"
    assert lines["how much battery is left"][1] == "Checking the battery"
    assert lines["tell me a joke"][1:] == ["This is not about your computer, so Groq is answering it"]     # nothing is measured for it
    assert "Right now: cpu" not in sent[-1]["facts"]
    assert len({tuple(x[1:]) for x in lines.values()}) == len(lines)


def test_every_sentence_exists_in_all_three_languages_with_the_same_gaps():
    import re
    for key, said in texts.T.items():
        assert len(said) == 3 and len({frozenset(re.findall(r"{(\w+)", s)) for s in said}) == 1, key
