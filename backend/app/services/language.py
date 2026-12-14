"""Understanding a typed sentence: the project's own small language model.

It answers one question: what does the person want? (see data/language/examples.txt for the meanings it knows)
Letters and words are turned into TF-IDF numbers and a logistic regression picks the meaning. Parts of words are used too, so
small spelling mistakes do not matter. It knows English, Hindi, and Hindi typed in English letters (Hinglish). Which resource is meant (CPU, memory, disk, network) comes from a word list.
It never says what is wrong with the machine: that is measured by services/diagnosis.py.

Trained by train_models.py, or alone by train_language.py. Measured on data/language/check.txt, sentences it has never seen."""
import re
import unicodedata
from functools import lru_cache

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import SGDClassifier
from sklearn.pipeline import make_pipeline, make_union

from .. import config
from . import features

DATA = config.DATA_DIR / "language"
FILE = "language.pkl"
SURE = 0.30                  # below this the sentence was not understood
CLEAR = 0.60                 # above this it is right about 8 times in 10; below it the online AI gives a second opinion

# words that are Hindi when typed in English letters, and are not English words
HINGLISH = set("""hai hain kya kyu kyun kyon mera meri mere karo kardo karu karna raha rahi rahe nahi nahin kaise kaun kitna kitni kitne isko ise iska
                  theek thik shuru roko batao dikhao chalao chalu matlab kuch bahut zyada jyada wapas pehle abhi yeh tum aap hota hoti hua gaya
                  namaste shukriya dhanyavaad samjhao hatao khatam gadbad dikkat dheere garam sabse kaunsa yaar""".split())
ENGLISH = set("the my is are what will has how why you which please can".split())       # common in English, rare in other languages

TOPICS = {
    "cpu": "cpu सीपीयू processor processors core cores fan hot heat heating overheating",
    "memory": "memory ram swap मेमोरी रैम स्वैप",
    "disk": "disk disks drive ssd storage saving files file डिस्क",
    "network": "network internet wifi download downloads downloading upload uploads buffering traffic connection नेटवर्क इंटरनेट",
}
KINDS = {**TOPICS, "bursty": "bursty bursts burst", "stress": "stress everything mixed"}
LEVELS = {"low": "low light small little gentle easy", "high": "high heavy big strong hard full maximum max lots"}
_model = None


def sentences(name):
    """[(sentence, meaning)] from a file with [meaning] headings"""
    out, meaning = [], None
    for line in (DATA / name).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            meaning = line.strip("[]")
        else:
            out.append((line, meaning))
    return out


def clean(text):
    text = text.lower().replace("’", "'").replace("what's", "what is").replace("it's", "it is").replace("who's", "who is")
    kept = (c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in unicodedata.normalize("NFC", text))   # M: Hindi vowel signs
    return " ".join("".join(kept).split())


def make():
    words = TfidfVectorizer(preprocessor=clean, ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"\S+")
    letters = TfidfVectorizer(preprocessor=clean, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)
    return make_pipeline(make_union(words, letters), SGDClassifier(loss="log_loss", alpha=1e-4, max_iter=3000, class_weight="balanced", random_state=42))


def train():
    """fit on examples.txt, measure on check.txt; returns (model, scores)"""
    global _model
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    X, y = zip(*sentences("examples.txt"))
    Xt, yt = zip(*sentences("check.txt"))
    assert not {clean(x) for x in X} & {clean(x) for x in Xt}, "a check sentence is also a training example"
    cv = cross_val_predict(make(), X, y, cv=StratifiedKFold(5, shuffle=True, random_state=42))
    model = _model = make().fit(X, y)
    p = model.predict_proba(Xt)
    said, sure = model.classes_[p.argmax(1)], p.max(1) >= SURE
    right, hindi = said == np.array(yt), np.array([spoken(x) != "English" for x in Xt])
    return model, {"examples": len(X), "meanings": sorted(set(y)), "check_sentences": len(Xt),
                   "check_hindi": [int(right[hindi].sum()), int(hindi.sum())], "cv_accuracy": round(float(np.mean(cv == np.array(y))), 4), "check_accuracy": round(float(right.mean()), 4),
                   "check_answered": round(float(sure.mean()), 4), "check_accuracy_when_answered": round(float(right[sure].mean()), 4),
                   "note": "check sentences are not used for training; all sentences were written for this project, so real users may score lower"}


def load():
    global _model
    path = features.MODELS_DIR / FILE
    if _model is None:
        _model = joblib.load(path) if path.exists() else train()[0]       # about a second when the file is missing
    return _model


def _meant(text):
    """the words without a part that was ruled out: "not cpu, fix memory" is about memory"""
    words = clean(text)
    left = set(re.sub(r"\bnot (the |my )?\w+", " ", words).split())
    return left if _pick(left, KINDS) else set(words.split())


def _pick(words, groups):
    return next((name for name, listed in groups.items() if words & set(listed.split())), None)


@lru_cache
def _english():
    """the English words of the examples"""
    found = [set(clean(text).split()) for text, _ in sentences("examples.txt")]
    return set().union(*(words for words in found if not words & HINGLISH))


def spoken(text):
    """English, Hindi, Hinglish, or None when it is another language (or words the examples never use)"""
    if re.search("[\u0900-\u097f]", text):
        return "Hindi"
    words = clean(text).split()
    if any(ord(c) > 0x24F for c in text if c.isalpha()):
        return None
    if set(words) & HINGLISH:
        return "Hinglish"
    if set(words) & ENGLISH:
        return "English"
    known = _english()
    return None if len(words) >= 3 and sum(w not in known for w in words) / len(words) >= 0.5 else "English"


STOP_AND_GO = re.compile(r"\bstop[\s-]*(and|n|&)[\s-]*go\b", re.I)          # the name on our own button


def understand(text):
    text = STOP_AND_GO.sub("bursty", text)
    words = _meant(text)
    p = load().predict_proba([text])[0]
    best = int(p.argmax())
    return {"intent": str(load().classes_[best]), "confidence": round(float(p[best]), 3), "sure": bool(p[best] >= SURE and words), "clear": bool(p[best] >= CLEAR),
            "resource": _pick(words, TOPICS), "kind": "bursty" if words & set(KINDS["bursty"].split()) else _pick(words, KINDS), "level": _pick(words, LEVELS)}
