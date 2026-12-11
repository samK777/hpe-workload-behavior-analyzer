"""Labelled fault test: real accuracy for the anomaly detectors and the workload classifier.

For each fault: quiet period (label 0) -> the team's own generator (hpe_workload_generators.py, label 1)
-> recovery (label 0). Readings come from the team collector every 1.0 s, as in the training runs.
Nothing is trained and the V3 dataset is not touched: the saved models only make predictions.

  collect:  python eval/fault_test.py run              (about 30 min, writes eval/results/run_<os>_<time>.csv)
            python eval/fault_test.py run --quick      (about 2 min, to check it works)
  score:    python eval/fault_test.py score FILE [FILE ...]   (Mac and Windows files can be scored together)

Works on macOS, Windows and Linux. Close heavy apps first: anything else that loads the machine during a
quiet period counts against the detectors as a false alarm.
"""
import argparse
import json
import multiprocessing
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.core import hpe_collector, hpe_workload_generators as gen   # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
FAULTS = ["cpu_intensive", "memory_intensive", "disk_intensive", "network_intensive", "bursty", "stress"]
TRANSITION_S = 5          # rolling window length: the first 5 s after a change mix both sides


def _collect(quick):
    quiet, fault, recover = (10, 15, 5) if quick else (120, 120, 60)
    faults = FAULTS[:2] if quick else FAULTS
    rows = []
    phase = {"label": 0, "phase": "warmup", "fault": None, "changed_at": time.monotonic()}

    class Sink:
        def writerow(self, row):
            now = time.monotonic()
            rows.append({**row, "label": phase["label"], "phase": phase["phase"], "fault": phase["fault"],
                         "s_since_change": round(now - phase["changed_at"], 2)})

        def flush(self):
            pass

    col = hpe_collector.SystemCollector(output_file=None)
    col.writer = col.file = Sink()
    hpe_collector.psutil.cpu_percent(interval=None)
    hpe_collector.psutil.cpu_percent(interval=None, percpu=True)

    def sample_for(seconds):
        end = time.monotonic() + seconds
        nxt = time.monotonic()
        while time.monotonic() < end:
            nxt += 1.0
            col.collect("eval", "eval", "eval")
            time.sleep(max(nxt - time.monotonic(), 0))

    def set_phase(label, name, fault):
        phase.update(label=label, phase=name, fault=fault, changed_at=time.monotonic())

    if platform.system() == "Windows":           # keep the laptop awake while this process runs (reverts on exit)
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    sample_for(5)                                                      # warm-up, dropped when scoring
    for f in faults:
        print(f"[{datetime.now():%H:%M:%S}] {f}: quiet {quiet}s, fault {fault}s, recovery {recover}s", flush=True)
        set_phase(0, "quiet", f)
        sample_for(quiet)
        set_phase(1, "fault", f)
        p = multiprocessing.Process(target=getattr(gen, f), args=(fault,), kwargs={"intensity": "medium"})
        p.start()
        sample_for(fault)
        p.join(timeout=30)
        if p.is_alive():
            p.terminate()
        set_phase(0, "recovery", f)
        sample_for(recover)

    df = pd.DataFrame(rows)
    df["machine"] = {"Windows": "WIN", "Darwin": "MAC"}.get(platform.system(), platform.system().upper())
    if platform.system() != "Windows":
        df["gpu_percent"] = np.nan                                      # same rule as preprocess.py
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"run_{df.machine.iloc[0].lower()}_{datetime.now():%Y%m%d_%H%M%S}{'_quick' if quick else ''}.csv"
    df.to_csv(out, index=False)
    print(f"saved {out} ({len(df)} readings)")
    return out


def _metrics(y, flag, score):
    from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score
    return {"precision": round(precision_score(y, flag, zero_division=0), 3),
            "recall": round(recall_score(y, flag, zero_division=0), 3),
            "f1": round(f1_score(y, flag, zero_division=0), 3),
            "roc_auc": round(roc_auc_score(y, score), 3) if len(set(y)) > 1 else None}


def score(files):
    from app.services import diagnosis, features
    if not diagnosis.ready():
        sys.exit("models missing: run train_models.py first")
    m, meta = diagnosis.load(), features.meta()
    parts = []
    for i, f in enumerate(files):
        raw = pd.read_csv(f, low_memory=False)
        raw["run"] = i
        X = features.build(raw, meta)                     # one continuous run, rolling features as live
        out = raw[["run", "machine", "phase", "fault", "label", "s_since_change"]].copy()
        out["iforest"] = -m["iso"].score_samples(X)
        out["iforest_flag"] = m["iso"].predict(X) == -1
        out["copod"] = m["copod"].decision_function(X)
        out["copod_flag"] = out["copod"] > m["copod"].threshold_
        if m["gmm"] is not None:
            out["gmm"] = -m["gmm"].score_samples(X[meta["gmm"]["features"]].values)
            out["gmm_flag"] = out["gmm"] > meta["gmm"]["threshold"]
        labels = [meta["labels"][int(c)] for c in m["rf"].classes_]
        out["rf_says"] = [labels[i] for i in m["rf"].predict_proba(X).argmax(1)]
        parts.append(out)
    d = pd.concat(parts, ignore_index=True)
    d = d[d.phase != "warmup"]
    steady = d[d.s_since_change >= TRANSITION_S]          # leave out the 5 s straight after each change
    detectors = [c for c in ["iforest", "copod", "gmm"] if c in d]

    report = {"files": [str(f) for f in files], "readings": int(len(d)), "steady_readings": int(len(steady)),
              "machines": sorted(d.machine.unique().tolist()), "transition_s_excluded": TRANSITION_S}
    for name, sub in [("all", steady)] + [(mc, steady[steady.machine == mc]) for mc in sorted(steady.machine.unique())]:
        r = {}
        for det in detectors:
            r[det] = _metrics(sub.label, sub[f"{det}_flag"], sub[det])
            quiet = sub[sub.label == 0]
            r[det]["false_alarms_per_hour"] = round(quiet[f"{det}_flag"].sum() / (len(quiet) / 3600), 1) if len(quiet) else None
            r[det]["recall_by_fault"] = sub[sub.label == 1].groupby("fault")[f"{det}_flag"].mean().round(3).to_dict()
            delays = {}
            for (run, fault), g in d[d.phase == "fault"].groupby(["run", "fault"]):
                hit = g[g[f"{det}_flag"]]
                delays.setdefault(fault, []).append(float(hit.s_since_change.iloc[0]) if len(hit) else None)
            r[det]["first_flag_after_s"] = delays
        flt = sub[sub.label == 1]
        r["random_forest"] = {"accuracy_during_faults": round(float((flt.rf_says == flt.fault).mean()), 3),
                              "accuracy_by_fault": flt.assign(ok=flt.rf_says == flt.fault).groupby("fault").ok.mean().round(3).to_dict(),
                              "said_during_faults": flt.groupby("fault").rf_says.agg(lambda s: s.value_counts().head(3).to_dict()).to_dict(),
                              "said_during_quiet": sub[sub.label == 0].rf_says.value_counts().head(4).to_dict()}
        report[name] = r
    RESULTS.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    out = RESULTS / f"score_{stamp}.json"
    out.write_text(json.dumps(report, indent=1, default=str))
    html = RESULTS / f"score_{stamp}.html"
    html.write_text(_html(report), encoding="utf-8")
    print(json.dumps(report["all"], indent=1, default=str))
    print(f"saved {out}\nsaved {html}")
    return report, html


def _html(report):
    """one readable page: a table per machine group, plus what the classifier said"""
    names = {"iforest": "Isolation Forest (Ujjwal)", "copod": "COPOD (Ujjwal)", "gmm": "GMM (Avichal)"}
    pct = lambda v: "-" if v is None else f"{100 * v:.0f}%"
    caught = lambda v: ", ".join(k.replace("_intensive", "") + ": " + pct(x) for k, x in v["recall_by_fault"].items())
    parts = [f"<h1>Labelled fault test</h1><p>Machines: {', '.join(report['machines'])} &middot; "
             f"{report['steady_readings']} readings scored (the {report['transition_s_excluded']} s after each change "
             f"are left out). Nothing was trained on these readings.</p>"]
    for group in ["all"] + report["machines"]:
        r = report.get(group)
        if not r or (group != "all" and len(report["machines"]) == 1):
            continue
        rows = "".join(
            f"<tr><td>{names[d]}</td><td>{pct(v['precision'])}</td><td>{pct(v['recall'])}</td><td>{pct(v['f1'])}</td>"
            f"<td>{v['roc_auc']}</td><td>{v['false_alarms_per_hour']}</td>"
            f"<td>{caught(v)}</td></tr>"
            for d, v in r.items() if d in names)
        rf = r["random_forest"]
        by = ", ".join(f"{k}: {pct(x)}" for k, x in rf["accuracy_by_fault"].items())
        quiet = ", ".join(f"{k} ({n})" for k, n in rf["said_during_quiet"].items())
        parts.append(
            f"<h2>{'All machines' if group == 'all' else group}</h2>"
            "<table><tr><th>Detector</th><th>Precision</th><th>Recall</th><th>F1</th><th>ROC-AUC</th>"
            f"<th>False alarms / hour</th><th>Caught, by fault</th></tr>{rows}</table>"
            f"<p><b>Random Forest named the fault correctly {pct(rf['accuracy_during_faults'])} of the time</b> ({by}).<br>"
            f"While the machine was quiet it said: {quiet}.</p>")
    parts.append("<p class=n>Precision: when it raised an alarm, how often something was really running. Recall: how much "
                 "of the fault time it caught. False alarms / hour: alarms while nothing was running.</p>")
    css = ("body{font-family:Segoe UI,Helvetica,sans-serif;max-width:980px;margin:32px auto;padding:0 16px;color:#222}"
           "table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border:1px solid #ddd;padding:6px 8px;"
           "text-align:left;font-size:14px}th{background:#f3f3f3}.n{color:#666;font-size:13px}")
    return f"<!DOCTYPE html><html><head><meta charset=utf-8><title>Fault test</title><style>{css}</style></head><body>{''.join(parts)}</body></html>"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    r.add_argument("--quick", action="store_true")
    r.add_argument("--no-score", action="store_true")
    s = sp.add_parser("score")
    s.add_argument("files", nargs="+")
    a = ap.parse_args()
    if a.cmd == "run":
        path = _collect(a.quick)
        if not a.no_score:
            import webbrowser
            webbrowser.open(score([path])[1].resolve().as_uri())          # results page opens by itself
    else:
        import webbrowser
        webbrowser.open(score(a.files)[1].resolve().as_uri())
