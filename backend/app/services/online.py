"""The online AI: Groq writes the answers on the Ask page. Nothing is installed or downloaded for it.

  question + our own checked answer + the facts measured here (services/computer.py) -> our small online service (supabase/functions/answer), which holds the key -> Groq

It only writes sentences. The diagnosis, the fix, whether a program may be closed and every button come from the project's own models and code.
Every failure is quiet and quick: the caller gets None and gives our own answer."""
import re
import threading
import time
import unicodedata

import httpx

from .. import config

_web = httpx.Client(timeout=httpx.Timeout(20, connect=4))
LONGEST = 4000                                           # the online service takes no more facts than this
KNOWN_S, RETRY_S = 300, 30                               # how long "ready" and "not ready" are believed
_seen = {"until": 0.0, "ready": False, "model": None, "note": "not checked yet"}
_checking = threading.Lock()


def _set(ready, note=None, model=None):
    _seen.update(ready=ready, note=note, model=model or _seen["model"], until=time.time() + (KNOWN_S if ready else RETRY_S))


def _check():
    if not config.ONLINE_AI:
        return _set(False, "switched off (ONLINE_AI=false)")
    try:
        r = _web.get(config.ONLINE_AI_URL, timeout=5).raise_for_status().json()
        _set(r["ready"] is True, None if r["ready"] is True else "the online service is not set up yet", r.get("model"))
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        _set(False, "the online service cannot be reached")


def ready():
    """may a question be sent? Looked up at most every few minutes, and again half a minute after a failure"""
    if time.time() > _seen["until"]:
        with _checking:
            if time.time() > _seen["until"]:
                _check()
    return _seen["ready"]


def status():
    now = ready()
    return {"active": now, "model": _seen["model"] if now else None, "note": _seen["note"]}


def numbers(text):
    """every number in a text, whatever digits its language uses"""
    plain = "".join(str(unicodedata.digit(c)) if unicodedata.digit(c, None) is not None else c for c in text)
    return {n.rstrip(".").lstrip("0") or "0" for n in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3})", "", plain))}


SMALL = re.compile(r"(?<![\d.,])\d(?![\d.,]*\d)(?!\s*(?:%|[kmgt]b|mhz|ghz))", re.I)            # "2 ways", "step 1": not a measurement
ALWAYS = {"0", ".30", ".3", "1"}                         # the stress scale


def measured(answer, *sources):
    """the answer without the sentences that name a number nobody measured"""
    known = ALWAYS.union(*(numbers(s) for s in sources))
    return " ".join(s for s in re.split(r"(?<=[.!?।])\s+", answer) if numbers(SMALL.sub("", s)) <= known)


def ask(question, facts):
    """{"answer", "meaning", "kind", "language"} or None"""
    if not ready():
        return None
    try:
        r = _web.post(config.ONLINE_AI_URL, json={"question": question, "facts": facts[:LONGEST]})
        out = r.raise_for_status().json()
        said = " ".join(out["answer"].replace("**", "").split())
        if out["about_computer"]:
            said = measured(said, facts, question)
        return {"answer": said, "meaning": out["meaning"], "kind": None if out["kind"] == "none" else out["kind"],
                "language": out["language"].strip().title()} if said else None
    except httpx.HTTPStatusError as e:
        _set(False, "the free limit is used up for the moment" if e.response.status_code == 429 else "the online service has no answer right now")
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        _set(False, "the online service cannot be reached")
    return None
