"""Learning from fixes. A fix slows a program down, so the best one is the gentlest that still brings the stress down. Every real fix
ends with a measurement, so this computer finds out by itself which of the safe fixes that is. It costs the person nothing: no extra
tests, no waiting, no internet. The results stay in one small file on this computer.

What keeps the quality level:
  - only fixes that already passed the safety rules are compared, and the optimiser's choice is used until another one has proved itself
  - a gentler one is tried on every third fix at most, only when the simulator rates it about as good, and never again after it failed
  - it takes over when it lets the program do clearly more work, and loses its place as soon as it fails more often"""
import json
import logging
import threading
from statistics import fmean

from .. import config

ENOUGH = 3          # real results before a fix is judged
RECENT = 10         # older results of the same fix no longer count, so it keeps adapting
CLEARLY = 1.2       # at least 20% more work than with the optimiser's choice
CLOSE = 0.05        # how much worse the simulator's score may be for a fix to be tried
TRY_EVERY = 3
_lock = threading.Lock()
log = logging.getLogger("uvicorn.error")


def _name(settings):
    return " ".join(f"{float(settings[k]):.2f}" for k in config.KNOBS)


def results():
    """oldest first; a line cut off by a crash is skipped"""
    out = []
    try:
        lines = config.LEARNED_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            r = json.loads(line)
            out.append({"scenario": r["scenario"], "fix": str(r["fix"]), "worked": bool(r["worked"]), "work": float(r["work"])})
        except (ValueError, KeyError, TypeError):
            continue
    return out


def record(scenario, settings, worked, work):
    """work: how much of its work the program could still do after the fix, 0 to 1"""
    row = {"scenario": scenario, "fix": _name(settings), "worked": bool(worked), "work": round(min(max(float(work), 0.0), 1.0), 3)}
    try:
        with _lock, config.LEARNED_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError as e:                     # a full disk must never spoil a fix that worked
        log.warning("the result of this fix could not be remembered: %s", e)


def choose(scenario, safe):
    """safe: fixes that passed the rules, each with `settings` and `predicted`. Returns (the one to use, why)"""
    usual = min(safe, key=lambda t: t["predicted"]["score"])
    seen = [r for r in results() if r["scenario"] == scenario]
    of = {_name(t["settings"]): [r for r in seen if r["fix"] == _name(t["settings"])][-RECENT:] for t in safe}
    rows = lambda t: of[_name(t["settings"])]                                                         # noqa: E731
    rate = lambda t: fmean(r["worked"] for r in rows(t))                                              # noqa: E731
    work = lambda t: fmean(r["work"] for r in rows(t))                                                # noqa: E731
    if len(rows(usual)) < ENOUGH:
        return usual, "the optimiser's choice"
    if len(seen) % TRY_EVERY == 0:
        p = usual["predicted"]
        new = [t for t in safe if len(rows(t)) < ENOUGH and all(r["worked"] for r in rows(t)) and t["predicted"]["score"] <= p["score"] + CLOSE
               and (t["predicted"]["collateral"] < p["collateral"] or rate(usual) < 1)]
        if new:
            return min(new, key=lambda t: t["predicted"]["collateral"]), "trying a gentler safe fix, to learn whether it works here too"
    best = max((t for t in safe if len(rows(t)) >= ENOUGH), key=lambda t: (rate(t), work(t)))
    if rate(best) > rate(usual):
        return best, f"worked more often on this computer: {rate(best):.0%} instead of {rate(usual):.0%}"
    if work(best) >= CLEARLY * work(usual):
        return best, f"works here too and is gentler: the program keeps {work(best):.0%} of its speed instead of {work(usual):.0%}"
    return usual, "the optimiser's choice, confirmed by real fixes"


def summary():
    """what was learned so far, per problem"""
    cases = {}
    for r in results():
        cases.setdefault(r["scenario"], []).append(r)
    mean = lambda rows: round(fmean(r["work"] for r in rows), 2)                                      # noqa: E731
    return [{"scenario": s, "fixes": len(rows), "worked": sum(r["worked"] for r in rows), "different_fixes": len({r["fix"] for r in rows}),
             "first_work_kept": mean(rows[:ENOUGH]), "latest_work_kept": mean(rows[-ENOUGH:])} for s, rows in sorted(cases.items())]
