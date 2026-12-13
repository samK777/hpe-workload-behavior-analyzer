"""Answers a typed question in simple language.

  sentence -> services/language.py (our own model) says what is wanted -> the project's models and measurements give the facts ->
  a short answer (services/texts.py), the facts behind it, and buttons for what can be done next

Answering never changes anything: whatever would change something is returned as a button that calls one of the normal endpoints,
so a misunderstood sentence cannot start, fix or stop anything. English, Hindi and Hinglish need nothing else.
services/translator.py (Qwen) adds other languages and explains words we have no text for."""
import logging
import os
import re
from contextlib import contextmanager
from functools import cached_property

from .. import config
from ..db import store
from ..errors import ApiError
from . import containers, diagnosis, docker_setup, features, language, telemetry, texts, translator

log = logging.getLogger("uvicorn.error")
PARTS = telemetry.RESOURCES
OURS = "@this tool"                                     # our own process and the one that started it
# parts of the operating system, or needed for the tests: never something to close
SYSTEM = re.compile(r"(kernel_task|launchd|WindowServer|loginwindow|mds.*|coreaudiod|com\.apple\..*|System|Registry|Memory Compression|svchost|csrss|lsass|"
                    r"services|smss|wininit|winlogon|dwm|explorer|MsMpEng|vmmem.*|systemd.*|init|sshd|dockerd|containerd.*|com\.docker.*|colima|limactl|qemu.*)$", re.I)
WORTH = {"cpu": 10.0, "memory": 5.0}                    # below this (%), closing a program changes nothing a person would notice


def button(kind, label, method, path, body=None):
    return {"kind": kind, "label": label, "method": method, "path": path, "body": body}


def fact(label, value):
    return {"label": label, "value": value}


def level_of(stress):
    return "calm" if stress < 0.15 else "busy" if stress < config.THETA else "high" if stress < 0.7 else "very_high"


class Steps:
    """What is being done right now, for the progress lines. Each step is reported when it starts and again when its result is known"""

    def __init__(self, report=None):
        self.done, self.report = [], report or (lambda step: None)

    @contextmanager
    def __call__(self, text):
        step = {"n": len(self.done), "text": text, "result": None}
        self.done.append(step)
        self.report(dict(step))
        yield step
        self.report(dict(step))


class Moment:
    """the machine as it was when the question arrived. Each part is read when an answer first needs it, so "what is swap?" reads nothing"""

    def __init__(self, step, say):
        self.step, self.say = step, say

    def read(self):
        """everything now: the translator is a heavy program and would change the readings"""
        return self.stress, self.programs, self.diagnosis

    @cached_property
    def snap(self):
        with self.step(self.say("s_read")) as s:
            snap = self.snap = telemetry.snapshot()
            s["result"] = ", ".join(f"{self.say(p)} {self.now(p)}" for p in PARTS)
        return snap

    @cached_property
    def stress(self):
        return telemetry.stress(self.snap)

    @cached_property
    def programs(self):
        with self.step(self.say("s_programs")) as s:
            found = self.programs = {}                  # app -> [CPU %, memory %]; one app often runs as many processes
            for p in telemetry.top_processes(10_000):
                name = OURS if p["pid"] in (os.getpid(), os.getppid()) else re.sub(r"( Helper.*|\.exe)$", "", p["name"] or "?")
                use = found.setdefault(name, [0.0, 0.0])
                use[0] += p["cpu_percent"] or 0
                use[1] += p["memory_percent"] or 0
            if found:
                s["result"] = self.say("d_programs", n=len(found), cpu=_name(self.busiest()[0][0], self.say), memory=_name(self.busiest("memory")[0][0], self.say))
        return found

    diagnosis = property(lambda self: self._compared[0])
    error = property(lambda self: self._compared[1])

    @cached_property
    def _compared(self):
        with self.step(self.say("s_compare")) as s:
            try:
                if not diagnosis.ready():
                    raise ApiError(503, "models_missing", "The models are not trained yet. Run train_models.py first.")
                if not features.sampler.running:
                    features.sampler.start()
                d = diagnosis.diagnose_live()
                s["result"] = self.say("d_compare", s=d["alarming_seconds"], found=self.say("yes" if d["problem"] else "no"))
                return d, None
            except (features.Collecting, ApiError) as e:
                error = e
            except Exception as e:                      # only the question "what is wrong?" needs this: the others are still answered
                log.error("the diagnosis failed", exc_info=e)
                error = e
            s["result"] = self.say("d_not_yet")
        return None, error

    def now(self, part):
        t = self.snap
        return {"cpu": f"{t['cpu_percent']:.0f}%", "memory": f"{t['memory_percent']:.0f}%",
                "disk": f"{t['disk_read_mbps'] + t['disk_write_mbps']:.1f} MB/s", "network": f"{t['network_mbps']:.2f} MB/s"}[part]

    def level(self, part):
        return level_of(self.stress[part])

    def busiest(self, part=None, n=1):
        k = 1 if part == "memory" else 0
        return sorted(((name, use[k]) for name, use in self.programs.items()), key=lambda x: -x[1])[:n]


    def closable(self, part):
        """the busiest program a person could close and would notice: (name, %) or None"""
        return next(((name, use) for name, use in self.busiest(part, 10)
                     if use >= WORTH[part] and name != OURS and not QWEN.match(name) and not SYSTEM.match(name)), None)


QWEN = re.compile(r"(llama-server|ollama)", re.I)


def _name(name, say):
    return say("own_program") if name == OURS else say("own_translator") if QWEN.match(name) else name


def _running(at, say):
    """the agent's running test containers, or None when Docker is off"""
    with at.step(say("s_tests")) as s:
        try:
            containers.host()
            run = [w for w in containers.list_workloads() if str(w.get("status", "")).lower().startswith("up")]
        except containers.DockerError as e:
            s["result"] = say("d_no_docker")
            at.docker_reason = e.reason
            return None
        s["result"] = say("d_tests", n=len(run))
        return run


def _no_docker(at, say):
    """says what is missing, with a button that does it"""
    if docker_setup.needs_restart():
        return say("restart_first"), [], []
    if docker_setup.busy():
        return say("docker_coming"), [], [button("docker", say("b_when_ready"), "POST", "/docker/start", {"install": True})]
    absent = at.docker_reason == "not_installed" and not docker_setup.installed()
    if absent and not docker_setup.installer():
        return say("get_docker", page=docker_setup.PAGE), [], []
    missing = absent or not docker_setup.windows_ready()
    can_open = docker_setup.WINDOWS or docker_setup.MAC
    if not missing and not (can_open and at.docker_reason in ("not_running", "not_installed")):
        return containers.WHY.get(at.docker_reason) or say("no_docker"), [], []
    return (say("offer_docker" if missing else "no_docker"), [],
            [button("docker", say("b_get_docker" if missing else "b_open_docker"), "POST", "/docker/start", {"install": True})])


def _load(w, say):
    kind = w if isinstance(w, str) else w.get("kind")
    return say(f"load_{kind}") if f"load_{kind}" in texts.T else str(kind or "")


def _start(kind, level, say):
    return button("start", say("b_start", load=_load(kind, say)), "POST", "/workloads", {"kind": kind, "intensity": level})


def _match(run, u):
    return next((w for w in run if u["kind"] and w.get("kind") == u["kind"]), run[0])


# every function: (what was understood, the sentence, the moment, say) -> (answer, facts, buttons)
def problem(u, text, at, say):
    facts = [fact(say(p), f"{at.now(p)}, {say(at.level(p))}") for p in PARTS]
    if isinstance(at.error, features.Collecting):
        return say("wait", s=at.error.need - at.error.have), facts, []
    if at.error:
        raise at.error
    d, asked = at.diagnosis, u["resource"]
    if not d["problem"]:
        worst = at.stress["worst_resource"]
        out = [say("fine")]
        if asked:
            out.append(say("asked", part=say(asked), now=at.now(asked), level=say(at.level(asked))))
        if at.stress["worst"] >= config.THETA and worst != asked:
            out.append(say("busiest_part", part=say(worst), now=at.now(worst)))
        if at.stress["memory"] >= config.THETA and "memory" in (worst, asked) and diagnosis.this_machine() == "MAC":
            out.append(say("mac_memory"))
        return " ".join(out + [say("ask_again")]), facts, []
    kind = d["workload_type"].replace("_intensive", "")
    cause = d["root_cause"] if d["root_cause"] and d["root_cause"]["resource"] else None     # None: no reading stands out
    if cause and kind in PARTS and cause["resource"].lower() != kind:
        kind = "unknown"                                # the two methods disagree: say what was seen, name no reason
    unsure = d["confidence"] < 0.5 and at.stress["worst"] < config.THETA
    out = [say("maybe" if unsure else "wrong"), say(f"is_{kind}" if f"is_{kind}" in texts.T else "is_unknown")]
    if cause:
        x = cause["signals"][0]
        out.append(say("sign", name=x["name"], value=f"{x['value']:g}", unit=x["unit"], usual=f"{x['usual']:g}").replace(" %", "%"))
    part = "memory" if kind == "memory" else "cpu"
    top = at.closable(part)
    out.append(say("close_it", name=top[0], use=f"{top[1]:.0f}% {say(part)}") if top else say("nothing_to_close"))
    if asked and kind in PARTS and asked != kind:
        out.append(say("points_elsewhere", asked=say(asked), found=say(kind)))
    return " ".join(out), facts + [fact(say("how_sure"), f"{d['confidence'] * 100:.0f}%")], []


def readings(u, text, at, say):
    shown = [u["resource"]] if u["resource"] else PARTS
    out = [say("now")] + [say("reading", part=say(p), now=at.now(p), level=say(at.level(p))) for p in shown]
    if u["resource"]:
        limit = telemetry.level(u["resource"], config.THETA)
        out.append(say("high_from", limit={"disk": f"{limit:.0f} MB/s", "network": f"{limit:,.0f} packets/s"}.get(u["resource"], f"{limit:.0f}%")))
    if shown == ["memory"]:
        out.append(say("gb", gb=f"{at.snap['memory_used_gb']:.1f}"))
    return " ".join(out), [fact(say("stress_of", part=say(p)), f"{at.stress[p]:.2f}") for p in shown], []


def programs(u, text, at, say):
    part = "memory" if u["resource"] == "memory" else "cpu"
    top = at.busiest(part, 3)
    if not top:
        return say("no_programs"), [], []
    out = [say("top_program", name=_name(top[0][0], say), part=say(part), use=f"{top[0][1]:.0f}%")]
    if u["resource"] in ("disk", "network"):
        out.append(say("not_per_program", part=say(u["resource"])))
    if part == "cpu":
        out.append(say("one_core"))
    return " ".join(out), [fact(_name(name, say), f"{use:.0f}% {say(part)}") for name, use in top], []


def start_load(u, text, at, say):
    if _running(at, say) is None:
        return _no_docker(at, say)
    kind = u["kind"] or "cpu"
    return say("can_start", load=_load(kind, say)), [], [_start(kind, u["level"] or "high", say)]


def stop_load(u, text, at, say):
    run = _running(at, say)
    if not run:
        return _no_docker(at, say) if run is None else (say("none_running"), [], [])
    chosen = [_match(run, u)] if u["kind"] else run
    return say("running", n=len(run)), [], [button("stop", say("b_stop", load=_load(w, say)), "DELETE", f"/workloads/{w['container']}") for w in chosen[:4]]


def fix(u, text, at, say):
    run = _running(at, say)
    if run is None:
        return _no_docker(at, say)
    if not run:
        part = "memory" if u["resource"] == "memory" else "cpu"
        top = at.closable(part)
        tip = [say("would_free", name=top[0], part=say(part))] if top else []
        return " ".join([say("only_mine"), *tip, say("start_first")]), [], [_start(u["kind"] or "cpu", "high", say)]
    w = _match(run, u)
    out = [say("can_fix", load=_load(w, say))] + ([] if config.AUTO_APPLY else [say("practice")])
    return " ".join(out), [], [button("fix", say("b_fix", load=_load(w, say)), "POST", "/fix/apply", {"container": w["container"]})]


def undo(u, text, at, say):
    run = _running(at, say)
    if run is None:
        return _no_docker(at, say)
    alive = {w["container"] for w in run}
    last = next((f for f in store.list("fixes", limit=50) if f["status"] == "kept" and f["container"] in alive), None)
    if last is None:
        return say("no_fix"), [], []
    return say("can_undo"), [], [button("undo", say("b_undo"), "POST", "/fix/rollback", {"fix_id": last["id"]})]


def history(u, text, at, say):
    with at.step(say("s_history")):
        problems, fixes = store.list("incidents", limit=200), store.list("fixes", limit=200)
    if not problems and not fixes:
        return say("no_history"), [], []
    n = lambda rows: "200+" if len(rows) == 200 else len(rows)      # noqa: E731
    return f"{say('history', problems=n(problems), fixes=n(fixes), worked=sum(1 for f in fixes if f.get('recovered')))} {say('see_pages')}", [], []


# a stress score on its own: 0, 0.00, 0.3, 1.0, not "10%" or "0 MB"
SCORE = re.compile(r"(?<![\w.,])(0(?:\.\d+)?|1\.0+|zero|शून्य)(?![\w%]|[.,]\d|\s*(?:%|percent|[mg]b|seconds?))", re.I)


def score(text, say):
    """what a number means that the person saw on the screen, with the last fix when it is the number that fix reached"""
    seen = SCORE.search(text)[1].lower()
    value = 0.0 if seen in ("zero", "शून्य") else float(seen)
    out = [say("score_zero") if value < 0.005 else say("score", n=seen, level=say(level_of(value)))]
    last = next((f for f in store.list("fixes", limit=1) if f.get("stress_after") is not None and f.get("recovered")), None)
    if last and abs(last["stress_after"] - value) < 0.01:
        out.append(say("score_fix", before=f"{last['stress_before']:.2f}", after=f"{last['stress_after']:.2f}"))
    return " ".join(out), [], []


def explain(u, text, at, say):
    words = set(language.clean(text).split())
    found = next((meaning for listed, meaning in texts.TERMS if words & set(listed.split())), None)
    if found:
        return found[say.number], [], []
    said = None
    if say.number == 0 and translator.model():
        with at.step(say("s_word")):
            said = translator.explain(text)
    return f"{said} {say('by_qwen')}" if said else say("no_word"), [], []


def simple(key):
    return lambda u, text, at, say: (say(key), [], [])


DO = {"problem": problem, "readings": readings, "programs": programs, "start_load": start_load, "stop_load": stop_load, "fix": fix,
      "undo": undo, "history": history, "explain": explain, "help": simple("hello"), "other": simple("only_this")}


def answer(text, report=None):
    """report: called with every progress line, see Steps"""
    step, spoken = Steps(report), language.spoken(text)
    say = texts.speaker(spoken)
    with step(say("s_understand")) as s:
        u = language.understand(text)
        s["result"] = say("d_understand", meaning=say(f"m_{u['intent']}"), sure=f"{u['confidence'] * 100:.0f}%") if spoken else None
    at = Moment(step, say)
    english, by, foreign = text, "our language model", spoken is None
    if (foreign or not u["clear"]) and translator.model():
        at.read()
        with step(say("s_qwen")) as s:
            second = translator.read(text)
            s["result"] = f"{second['language']}: {second['english']}" if second else say("d_no_qwen")
        if second:
            if foreign:
                spoken, english = second["language"].strip().title(), second["english"]
                u = language.understand(english)
            if not u["clear"]:                         # both our readings are unsure: take the translator's
                u |= {"intent": second["meaning"], "sure": True}
                by = "Qwen"
    if foreign and english == text:                    # nobody could read it
        u["sure"] = False
    say = texts.speaker(spoken)
    if SCORE.search(english) and (not u["sure"] or u["intent"] in ("explain", "other") or (u["intent"] in ("problem", "readings", "history") and not u["resource"])):
        u |= {"intent": "explain", "sure": True}
        said, facts, buttons = score(english, say)
    elif u["sure"]:
        said, facts, buttons = DO[u["intent"]](u, english, at, say)
        if config.LENT and u["intent"] in ("problem", "readings", "programs"):
            said += " " + say("lent_computer")
    else:
        said, facts, buttons = say("sorry") + (" " + say("no_language") if foreign else ""), [], []
    local = None
    if spoken in translator.WRITES and translator.model():
        with step(say("s_translate", language=spoken)) as s:
            local = translator.write(said, spoken)
            s["result"] = say("d_translated" if local else "d_not_translated")
    shown = spoken if local or spoken in texts.LANGUAGES else "English"
    return {"answer": local or said, "answer_english": said if local else None, "language": shown, "facts": facts, "actions": buttons,
            "understood": {"intent": u["intent"] if u["sure"] else None, "confidence": u["confidence"], "resource": u["resource"],
                           "english": english if english != text else None, "by": by},
            "examples": texts.EXAMPLES[texts.LANGUAGES.get(shown, 0)] if not u["sure"] or u["intent"] in ("help", "other") else [],
            "steps": step.done, "translator": translator.status(), "simulated": False}
