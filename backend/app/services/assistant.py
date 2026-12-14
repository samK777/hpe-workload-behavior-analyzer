"""Answers a typed question in simple language.

  sentence -> services/language.py (our own model) says what is wanted -> the project's models and measurements give the facts ->
  a short answer (services/texts.py), the facts behind it, and buttons for what can be done next

Answering never changes anything: whatever would change something is returned as a button that calls one of the normal endpoints,
so a misunderstood sentence cannot start, fix or stop anything. English, Hindi and Hinglish need nothing else.
Groq (services/online.py) then writes the answer from our checked answer and the measured facts, in any language.
When it cannot be reached, our own answer is given as it is."""
import logging
import os
import re
from contextlib import contextmanager
from functools import cached_property

from .. import config
from ..db import store
from ..errors import ApiError
from . import computer, containers, diagnosis, docker_setup, features, language, online, telemetry, texts

log = logging.getLogger("uvicorn.error")
PARTS = telemetry.RESOURCES
OURS = "@this tool"                                     # our own process and the one that started it
# parts of the operating system, or needed for the tests: never something to close
SYSTEM = re.compile(r"(kernel_task|launchd|WindowServer|loginwindow|mds.*|coreaudiod|Finder|Dock|SystemUIServer|ControlCenter|Control Cent(?:re|er)|Spotlight|cfprefsd|"
                    r"com\.apple\..*|System|Registry|Memory Compression|svchost|csrss|lsass|"
                    r"services|smss|wininit|winlogon|dwm|explorer|fontdrvhost|ctfmon|sihost|taskhostw|RuntimeBroker|ShellExperienceHost|StartMenuExperienceHost|SearchHost|"
                    r"MsMpEng|vmmem.*|systemd.*|init|sshd|dockerd|containerd.*|com\.docker.*|colima|limactl|qemu.*)$", re.I)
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

    def __init__(self, step, say, u, text):
        self.step, self.say, self.u = step, say, u
        self.closing = bool(u["intent"] == "programs" and set(language.clean(text).split()) & CLOSE)
        # the progress lines name a part only when the question does; "why is it slow?" is about all of them
        self.part = u["resource"] if u["sure"] and u["intent"] in ("readings", "programs", "computer") else None

    @cached_property
    def snap(self):
        with self.step(self.say("s_read_one", part=self.say(f"load_{self.part}")) if self.part else self.say("s_read")) as s:
            snap = self.snap = telemetry.snapshot()
            s["result"] = ", ".join(f"{self.say(p)} {self.now(p)}" for p in ([self.part] if self.part else PARTS))
        return snap

    @cached_property
    def stress(self):
        return telemetry.stress(self.snap)

    @cached_property
    def programs(self):
        most = self.part if self.part in WORTH else "cpu" if self.u["sure"] and self.u["intent"] == "programs" else None
        with self.step(self.say("s_programs_close") if self.closing else self.say("s_programs_most", part=self.say(f"load_{most}")) if most else self.say("s_programs")) as s:
            found = self.programs = {}                  # app -> [CPU %, memory %]; one app often runs as many processes
            for p in telemetry.top_processes(10_000):
                name = OURS if p["pid"] in (os.getpid(), os.getppid()) else re.sub(r"( Helper.*|\.exe)$", "", p["name"] or "?")
                use = found.setdefault(name, [0.0, 0.0])
                use[0] += p["cpu_percent"] or 0
                use[1] += p["memory_percent"] or 0
            if found and self.closing:
                s["result"] = ", ".join(name for name, _ in self.closable("memory", 3) or self.closable("cpu", 3)) or None
            elif found and most:
                s["result"] = ", ".join(f"{_name(name, self.say)} {use:.0f}%" for name, use in self.busiest(most, 3))
            elif found:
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
                s["result"] = self.say("d_problem" if d["problem"] else "d_fine", s=str(d["alarming_seconds"]).split()[0])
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


    def closable(self, part, n=1):
        """the busiest programs a person could close and would notice: [(name, %)]"""
        return [(name, use) for name, use in self.busiest(part, 20)
                if use >= WORTH[part] and name != OURS and not SYSTEM.match(name)][:n]



def _name(name, say):
    return say("own_program") if name == OURS else name


def _running(at, say):
    """the agent's running test containers, or None when Docker is off"""
    intent, kind = at.u["intent"], at.u["kind"]
    doing = {"undo": "s_tests_undo", "start_load": "s_tests_ready"}.get(intent) or ("s_tests_one" if kind else "s_tests")
    with at.step(say(doing, load=_load(kind, say) if kind else "")) as s:
        try:
            containers.host()
            run = [w for w in containers.list_workloads() if str(w.get("status", "")).lower().startswith("up")]
        except containers.DockerError as e:
            s["result"] = say("d_no_docker")
            at.docker_reason = e.reason
            return None
        s["result"] = say("d_tests", names=", ".join(_load(w, say) for w in run)) if run else say("d_no_tests")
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


def _of_kind(run, u):
    """the running tests that were meant: all of them when no part was named"""
    return [w for w in run if u["kind"] in (None, w.get("kind"))]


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
    out.append(say("close_it", name=top[0][0], use=f"{top[0][1]:.0f}% {say(part)}") if top else say("nothing_to_close"))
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


CLOSE = set("close closed closing shut quit kill band बंद".split())
COMMON = set("app apps computer helper host memory my program programs server service services system the this tool use user web window windows".split())


def programs(u, text, at, say):
    words = set(language.clean(text).split())
    named = next((n for n in at.programs if set(language.clean(n).split()) & words - COMMON), None)
    close = words & CLOSE
    if named:
        cpu, memory = at.programs[named]
        out = [say("one_program", name=named, cpu=f"{cpu:.0f}%", memory=f"{memory:.0f}%")]
        if close:
            out.insert(0, say("keep_open" if SYSTEM.match(named) else "may_close", name=named))
        return " ".join(out), [], []
    if close:
        part = "memory" if u["resource"] == "memory" or at.stress["memory"] >= at.stress["cpu"] else "cpu"
        top = at.closable(part, 3)
        return (say("close_it", name=top[0][0], use=f"{top[0][1]:.0f}% {say(part)}") if top else say("nothing_to_close")), [fact(n, f"{use:.0f}% {say(part)}") for n, use in top], []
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
    kind = u["kind"]
    if kind is None:                                    # "start a test", "which tests are there?"
        return say("which_test"), [], [_start(k, u["level"] or "high", say) for k in ("cpu", "memory", "disk", "network", "bursty", "stress")]
    return say("can_start", load=_load(kind, say)), [], [_start(kind, u["level"] or "high", say)]


def stop_load(u, text, at, say):
    run = _running(at, say)
    if not run:
        return _no_docker(at, say) if run is None else (say("none_running"), [], [])
    chosen, out = _of_kind(run, u), [say("running", n=len(run))]
    if not chosen:
        chosen, out = run, [say("none_of_kind", load=_load(u["kind"], say))] + out
    return " ".join(out), [], [button("stop", say("b_stop", load=_load(w, say)), "DELETE", f"/workloads/{w['container']}") for w in chosen[:4]]


def fix(u, text, at, say):
    run = _running(at, say)
    if run is None:
        return _no_docker(at, say)
    done = {f["container"]: f for f in store.list("fixes", limit=50) if f["status"] == "kept"}
    fitting = _of_kind(run, u)
    if not fitting:                                     # never offer another test instead of the one that was meant
        part, kind = u["resource"] or "cpu", u["kind"] or "cpu"
        top = at.closable(part, 3) if part in WORTH else []
        out = [say("none_of_kind", load=_load(kind, say))] if run else []
        out += [say("only_mine")] + ([say("would_free", name=top[0][0], part=say(part))] if top else [])
        return " ".join(out + [say("start_first")]), [fact(name, f"{use:.0f}% {say(part)}") for name, use in top], [_start(kind, "high", say)]
    w = next((x for x in fitting if x["container"] not in done), None)
    if w is None:
        w = fitting[0]
        return say("already_fixed", load=_load(w, say)), [], [
            button("undo", say("b_undo"), "POST", "/fix/rollback", {"fix_id": done[w["container"]]["id"]}),
            button("stop", say("b_stop", load=_load(w, say)), "DELETE", f"/workloads/{w['container']}")]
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
    n = lambda rows: "200+" if len(rows) == 200 else len(rows)      # noqa: E731
    with at.step(say("s_history")) as s:
        problems, fixes = store.list("incidents", limit=200), store.list("fixes", limit=200)
        s["result"] = say("d_history", problems=n(problems), fixes=n(fixes))
    if not problems and not fixes:
        return say("no_history"), [], []
    last = next((f for f in fixes if f.get("stress_after") is not None), None)
    shown = [say("last_fix" if last.get("recovered") else "last_fix_undone", before=f"{last['stress_before']:.2f}", after=f"{last['stress_after']:.2f}")] if last else []
    return " ".join(shown + [say("history", problems=n(problems), fixes=n(fixes), worked=sum(1 for f in fixes if f.get("recovered"))), say("see_pages")]), [], []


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


def term(text, u):
    """the listed explanation of one or two words in the sentence, or None"""
    words = set(language.clean(text).split())
    if u["kind"] and words & TESTS and not words & HARM:
        return texts.KINDS[u["kind"]]
    found = [meaning for listed, meaning in texts.TERMS if words & set(listed.split())]
    if len(found) > 1 and words & {"difference", "vs", "versus", "between", "farak", "फ़र्क", "अंतर"}:
        return tuple(" ".join(m[n] for m in found[:2]) for n in range(3))
    return found[0] if found else None


def explain(u, text, at, say):
    found = term(text, u)
    return found[say.number] if found else say("no_word"), [], []


def about_computer(u, text, at, say):
    what = computer.asked(set(language.clean(text).split()))
    with at.step(say(f"s_{what}" if f"s_{what}" in texts.T else "s_computer")):
        c = computer.specs()
    if what is None:
        return say("only_this"), [], []
    if what == "battery" and c["battery"] is None:
        what = "no_battery"
    facts = [fact(say("f_system"), c["system"]), fact(say("f_processor"), f"{c['processor']} ({c['cores']})"), fact(say("memory"), f"{c['memory_gb']} GB"), fact(say("disk"), f"{c['disk_gb']} GB")]
    out = [say(f"c_{what}", **c)]
    if what == "battery":
        out.append(say("plugged" if c["plugged"] else "unplugged"))
    return " ".join(out), facts if what == "system" else [], []


def simple(key):
    return lambda u, text, at, say: (say(key), [], [])


DO = {"problem": problem, "readings": readings, "programs": programs, "computer": about_computer, "start_load": start_load, "stop_load": stop_load, "fix": fix,
      "undo": undo, "history": history, "explain": explain, "help": simple("hello"), "other": simple("only_this")}
ACTIONS = {"start_load", "stop_load", "fix", "undo"}
ASKS = re.compile(r"^(what|why|how|will|is|are|does|do|did|which|who|when|where|should|compare)\b|\b(kya|kyun|kyu|kyon|kaise|kab|kaun|kitna|kitni|kitne)\b|क्या|क्यों|कैसे|कब|कौन|कितन", re.I)
TESTS = {"test", "tests", "टेस्ट"}
HARM = set("damage harm safe dangerous danger risk सुरक्षित नुकसान nuksaan nuksan".split())    # asked about safety, not what the test does
WANT = set("buy more need enough upgrade chahiye kharidna चाहिए खरीदना".split())
GENERAL = 0.70                                          # from here on a question that is not about the computer needs no readings
COVERED = 0.75                                          # from here on our own short answer fits the question


def uncovered(u, text):
    """is this a question that our own short answers do not cover? Then the online AI needs all the facts"""
    if u["intent"] in ACTIONS:
        return bool(ASKS.search(text.strip()))
    words = set(language.clean(text).split())
    if u["intent"] == "programs" and words & CLOSE and u["sure"]:
        return False                                    # whether a program may be closed is looked up, never guessed
    if u["intent"] == "computer":
        return not computer.asked(words)
    if u["intent"] == "explain" and u["sure"]:
        return not term(text, u) or len(words) > 8 or bool(words & WANT)
    return u["intent"] == "other" or not u["sure"] or u["confidence"] < COVERED


def ours(u, text, at, say):
    """our own answer: (text, facts, buttons)"""
    words = set(language.clean(text).split())
    if u["resource"] in ("memory", "disk") and words & WANT and u["intent"] not in ACTIONS:
        u |= {"intent": "computer", "sure": True}      # "do I need more RAM?": how much there is and how much is free
    elif not u["sure"] and u["resource"]:
        u |= {"intent": "readings", "sure": True}
    elif (not u["sure"] or u["intent"] in ("other", "help")) and term(text, u):
        u |= {"intent": "explain", "sure": True}       # a word we can explain is better than "I did not understand"
    elif u["intent"] == "fix" and not u["kind"] and ASKS.search(text.strip()):
        u["intent"] = "problem"                        # "how do I make my laptop faster?" is about the computer, not about a test
    if SCORE.search(text) and (not u["sure"] or u["intent"] in ("explain", "other") or (u["intent"] in ("problem", "readings", "history") and not u["resource"])):
        u |= {"intent": "explain", "sure": True}
        return score(text, say)
    if not u["sure"]:
        return say("sorry"), [], []
    said, facts, buttons = DO[u["intent"]](u, text, at, say)
    if config.LENT and u["intent"] in ("problem", "readings", "programs"):
        said += " " + say("lent_computer")
    return said, facts, buttons


def answer(text, report=None):
    """report: called with every progress line, see Steps"""
    step, spoken = Steps(report), language.spoken(text)
    say, foreign = texts.speaker(spoken), spoken is None
    with step(say("s_understand", q=text.strip() if len(text.strip()) <= 60 else text.strip()[:59] + "…")) as s:
        u = language.understand(text)
        about = say(f"m_{u['intent']}") + (f" ({_load(u['kind'], say)})" if u["kind"] and u["intent"] != "other" else "")
        s["result"] = None if foreign else say("d_understand" if u["sure"] else "d_unsure", meaning=about, sure=f"{u['confidence'] * 100:.0f}%")
    at, by, shown, got = Moment(step, say, u, text), "fallback", spoken or "English", None
    general = not foreign and u["intent"] == "other" and u["confidence"] >= GENERAL and not u["resource"]      # "how do I make tea?"
    needs_facts = not general and (foreign or uncovered(u, text) or u["intent"] == "problem")
    if foreign:
        u["sure"] = False
        said, facts, buttons = say("sorry"), [], []
    else:
        said, facts, buttons = ours(u, text, at, say)
    if u["intent"] == "programs" and set(language.clean(text).split()) & CLOSE:
        by = "own"                                      # whether a program may be closed is looked up, never written by an AI
    elif online.ready():
        known = [] if foreign or not u["sure"] or said in (say("only_this"), say("no_word")) else [f"OUR OWN CHECKED ANSWER\n{said}"]
        known += [f"{f['label']}: {f['value']}" for f in facts]
        known.append("BUTTONS SHOWN UNDER THE ANSWER: " + (", ".join(b["label"] for b in buttons) or "none"))
        if general:
            known.append("This question is not about the computer, so no facts are needed. Answer it from what you know.")
        if needs_facts:
            known.append(computer.sheet(at, texts.speaker("English")))
        with step(say("s_online_general" if general else "s_online_facts" if needs_facts else "s_online")) as s:
            got = online.ask(text, "\n".join(known))
            s["result"] = say("d_online" if got else "d_no_online")
    if got:
        by, said = "groq", got["answer"]
        if foreign:
            shown = got["language"]
        if got["meaning"] in ACTIONS and not buttons and (foreign or not u["clear"]):      # the words are Groq's, the buttons are always ours
            kind = got["kind"]
            buttons = DO[got["meaning"]](u | {"intent": got["meaning"], "kind": kind, "resource": kind if kind in PARTS else None}, text, at, say)[2]
            u["intent"] = got["meaning"]
        elif len(buttons) == 1 and not foreign and u["intent"] in ACTIONS and not uncovered(u, text) and buttons[0]["label"].lower() not in said.lower():
            by, said = "own", f"{ours(u, text, at, say)[0]} {say('press', button=buttons[0]['label'])}"      # "Fixing it now" would be untrue: nothing happens before the button is pressed
        u["sure"] = True
    elif by == "fallback" and (not u["sure"] or said in (say("no_word"), say("only_this"))):
        said += " " + say("no_online")
    return {"answer": said, "answered_by": by, "language": shown, "facts": facts, "actions": buttons,
            "understood": {"intent": u["intent"] if u["sure"] else None, "confidence": u["confidence"], "resource": u["resource"]},
            "examples": texts.EXAMPLES[texts.LANGUAGES.get(shown, 0)] if by != "groq" and (not u["sure"] or u["intent"] in ("help", "other")) else [],
            "steps": step.done, "simulated": False}
