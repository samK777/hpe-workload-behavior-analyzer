"""Member 3's safety rules (Samriddhi), run on the recommendations of Member 1 (Avichal) and Member 2 (Ujjwal).
The two adapters are the scripts Samriddhi uploaded, unchanged (src/optimization/safe_remediation/). They check the ranges, the 80% predicted-recovery
limit and, for Member 1, the memory and CPU caps that can kill or starve a service. All predictions are simulated.

For one of the dataset's cases: Member 2's settings if they pass, else Member 1's. For a measured container: fix_for().
If nothing passes, no fix is offered without a person's say-so."""
import csv
import sys

import numpy as np

from .. import config
from ..core import member3_member2_adapter as m2_rules

sys.modules.setdefault("member3_member2_adapter", m2_rules)       # the Member 1 adapter imports it by this name
from ..core import member3_member1_adapter as m1_rules            # noqa: E402
from . import learning, optimiser, telemetry                      # noqa: E402

ACTIONS_CSV = config.ACTIONS_CSV
SOURCES = {"member2": "Member 2, configuration optimiser (Ujjwal)", "member1": "Member 1, learned actions (Avichal)"}
NEEDS_PERSON = "nothing reaches 80% predicted recovery; a person has to decide (send approve_review: true to try the best of them anyway)"
OK = {"eligible_for_simulation_review": "passed", "use_safety_filtered_option_for_simulation_review": "passed with the safer option",
      "different_action_review_required": "needs a person: predicted recovery is below 80%",
      "blocked_invalid_or_low_success": "refused", "blocked_invalid": "refused", "escalate_no_action": "no action recommended"}


def check_settings(settings):
    """Are these six settings allowed at all? Out of range = refused, never clipped. Caps that Member 3 treats as risky are warnings."""
    problems, warnings = [], []
    for k, lo, hi in zip(config.KNOBS, config.LO, config.HI):
        try:
            v = m2_rules.number(settings.get(k), k)
        except ValueError as e:
            problems.append(str(e))
            continue
        if not lo <= v <= hi:
            problems.append(f"{k}={v:g} outside [{lo:g}, {hi:g}]")
        if k == "workers" and not v.is_integer():
            problems.append("workers must be a whole number")
        if k == "mem_cap" and v < 0.45:
            warnings.append("a memory cap below 0.45 can kill the service")
        if k == "cpu_cap" and v < 0.18:
            warnings.append("a CPU cap below 0.18 can starve the service")
    return {"passed": not problems, "problems": problems, "warnings": warnings}


def _rows(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        return {(r["scenario"], r["severity"]): r for r in csv.DictReader(f)}


def _short(source, r):
    sel = r.get("selected") if source == "member1" else None
    p = r["predicted_outcomes"]
    ok = OK[r["decision"]].startswith("passed")
    return {"source": source, "name": SOURCES[source], "passed": ok, "decision": OK[r["decision"]],
            "reasons": r.get("warnings", []) + r["errors"], "settings": (r["parameters"] or None) if ok or source == "member2" else None,
            "predicted_success": sel["pred_success"] if sel else p["success_probability"], "simulated": True}


def review(scenario, severity):
    """both recommendations for one case, checked; `settings` is the one to use, or None when a person has to decide"""
    if scenario not in config.SCENARIOS or severity not in config.SEVERITIES:
        raise KeyError(f"unknown scenario/severity: {scenario}/{severity}")
    key = (scenario, severity)
    checked = [_short("member2", m2_rules.audit_recommendation(_rows(config.RECOMMENDED_CSV)[key], *key)),
               _short("member1", m1_rules.audit_row(_rows(ACTIONS_CSV)[key], *key))]
    best = next((c for c in checked if c["passed"]), None)
    return {"scenario": scenario, "severity": severity, "approved": best is not None,
            "settings": best and best["settings"], "source": best and best["source"],
            "predicted_success": best and best["predicted_success"], "checked": checked,
            "message": f"use the settings from {best['name']}" if best else
                       NEEDS_PERSON,
            "simulated": True}


def nearest_severity(scenario, stress):
    """the dataset's severity whose stress levels are closest to the measured ones: a lookup key for the fix, not a diagnosis"""
    scen, _ = optimiser.load_scenarios()
    rows = scen[scen.scenario == scenario]
    d = np.linalg.norm(rows[["p_cpu", "p_memory", "p_disk", "p_network"]].to_numpy() - [stress[r] for r in telemetry.RESOURCES], axis=1)
    return str(rows.severity.iloc[int(d.argmin())])


def fix_for(scenario, stress):
    """The fix for a stress that was measured, instead of one of the dataset's 18 cases:
      1. every recommendation for this scenario that passed the rules is tried in the optimiser's simulator on the measured stress
      2. when none reaches the limit there, the optimiser itself searches for this stress (about 1 s), and Member 3's rules check the result
      3. when several are safe, the results of earlier real fixes on this computer decide (learning.py)
    Same shape as review(), plus `tried` and `why`."""
    out = review(scenario, nearest_severity(scenario, stress))
    tried = []
    for sev in config.SEVERITIES:
        for c in review(scenario, sev)["checked"]:
            if c["passed"]:
                p = optimiser.predict(c["settings"], stress)
                tried.append({**c, "from_severity": sev, "predicted_success": round(p["success"], 3), "predicted": p})
    good = [t for t in tried if t["predicted_success"] >= m2_rules.MIN_PREDICTED_SUCCESS]
    if not good:
        settings, p = optimiser.search(stress)
        row = {"scenario": scenario, "severity": out["severity"], "simulated": True, **settings, "pred_success": p["success"], "pred_mttr_s": p["mttr_s"]}
        c = _short("member2", m2_rules.audit_recommendation(row, scenario, out["severity"]))
        tried.append({**c, "source": "search", "name": "Member 2's optimiser, searching for the measured stress (Ujjwal)", "from_severity": None,
                      "predicted_success": round(p["success"], 3), "predicted": p})
        good = [tried[-1]] if c["passed"] else []
    best, why = learning.choose(scenario, good) if good else (None, None)
    return out | {"approved": best is not None, "settings": best and best["settings"], "source": best and best["source"],
                  "predicted_success": best and best["predicted_success"], "tried": tried, "why": why,
                  "message": f"use the settings from {best['name']}" if best else NEEDS_PERSON}


def scenario_of(samples):
    """which scenario a container is in, from its last few stress measurements (oldest first); None when nothing is too high"""
    above = [[r for r in telemetry.RESOURCES if s[r] >= config.THETA] for s in samples]
    high = {r for a in above for r in a}
    if not high:
        return None
    if len(high) > 1:
        return "multi_resource"
    if high == {"cpu"}:
        return "cpu_saturation" if all(above) else "cpu_bursts"
    return {"memory": "memory_pressure", "disk": "disk_io_heavy", "network": "network_flood"}[high.pop()]
