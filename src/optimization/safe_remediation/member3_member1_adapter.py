#!/usr/bin/env python3
"""Validate Member 1's learned menu recommendation before simulation review."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any

from member3_member2_adapter import audit_trial_log, validate_llm_plan


BOUNDS = {
    "cpu_cap": (0.10, 1.00),
    "mem_cap": (0.10, 1.00),
    "io_cap": (0.10, 1.00),
    "net_cap": (0.10, 1.00),
    "workers": (1.0, 16.0),
    "priority": (0.0, 1.0),
}
SCENARIOS = {"cpu_saturation", "memory_pressure", "disk_io_heavy", "network_flood", "multi_resource", "cpu_bursts"}
SEVERITIES = {"low", "medium", "high"}
WORKLOAD_TO_SCENARIO = {
    "cpu_intensive": "cpu_saturation",
    "memory_intensive": "memory_pressure",
    "disk_intensive": "disk_io_heavy",
    "network_intensive": "network_flood",
    "stress": "multi_resource",
    "bursty": "cpu_bursts",
}
TARGETS = (0.3, 0.5, 0.7, 0.9)
PRIORITIES = (0.1, 0.4, 0.7)
WORKER_COUNTS = (2, 4, 8)
THETA = 0.30
MIN_SUCCESS = 0.80
NOOP_ACTION_ID = 36


def num(value: Any, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def params_for_action(action_id: int, stress: dict[str, float]) -> dict[str, Any]:
    """Recreate Member 1's documented catalogue mapping from action id and stress."""
    if action_id == NOOP_ACTION_ID:
        return {"cpu_cap": 1.0, "mem_cap": 1.0, "io_cap": 1.0, "net_cap": 1.0,
                "workers": 4, "priority": 0.5}
    if not 0 <= action_id < NOOP_ACTION_ID:
        raise ValueError("action_id must be from 0 to 36")
    k_index, remainder = divmod(action_id, 9)
    priority_index, worker_index = divmod(remainder, 3)
    target = TARGETS[k_index]
    caps = {}
    for name in ("cpu", "memory", "disk", "network"):
        level = stress[name]
        requested = target * THETA / max(level, 1e-9) if level > target * THETA else 1.0
        caps[{"cpu": "cpu_cap", "memory": "mem_cap", "disk": "io_cap", "network": "net_cap"}[name]] = round(min(1.0, max(0.10, requested)), 3)
    return {
        **caps,
        "workers": WORKER_COUNTS[worker_index],
        "priority": PRIORITIES[priority_index],
    }


def match_row(path: Path, scenario: str, severity: str) -> dict[str, Any]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = [row for row in csv.DictReader(stream)
                if row.get("scenario") == scenario and row.get("severity") == severity]
    if len(rows) != 1:
        raise ValueError(f"Expected exactly one recommendation for {scenario}/{severity}; found {len(rows)}")
    return rows[0]


def audit_row(row: dict[str, Any], scenario: str, severity: str) -> dict[str, Any]:
    errors = []
    if row.get("scenario") != scenario or row.get("severity") != severity:
        errors.append("Recommendation does not match the requested scenario and severity")
    if str(row.get("simulated", "")).lower() != "true":
        errors.append("Only simulated recommendations are accepted by this offline adapter")

    try:
        action_value = num(row.get("action_id"), "action_id")
        if not action_value.is_integer():
            raise ValueError("action_id must be an integer")
        action_id = int(action_value)
        if not 0 <= action_id <= NOOP_ACTION_ID:
            raise ValueError("action_id must be from 0 to 36")
    except ValueError as exc:
        action_id = -1
        errors.append(str(exc))

    try:
        stress = {name: num(row.get(f"p_{name}"), f"p_{name}")
                  for name in ("cpu", "memory", "disk", "network")}
        if any(not 0 <= value <= 1 for value in stress.values()):
            errors.append("Member 1 stress inputs must be between 0 and 1")
    except ValueError as exc:
        stress = {name: 0.0 for name in ("cpu", "memory", "disk", "network")}
        errors.append(str(exc))

    params: dict[str, Any] = {}
    for key, (lower, upper) in BOUNDS.items():
        try:
            value = num(row.get(key), key)
            if not lower <= value <= upper:
                errors.append(f"{key}={value:g} outside allowed range [{lower:g}, {upper:g}]")
            if key == "workers" and not value.is_integer():
                errors.append("workers must be an integer")
            params[key] = int(value) if key == "workers" and value.is_integer() else value
        except ValueError as exc:
            errors.append(str(exc))

    expected = None
    if action_id >= 0 and all(0 <= x <= 1 for x in stress.values()):
        try:
            expected = params_for_action(action_id, stress)
            if params != expected:
                errors.append("Settings do not match the Member 1 action_id and supplied stress context")
        except ValueError as exc:
            errors.append(str(exc))

    if action_id != NOOP_ACTION_ID:
        target = row.get("target_share_of_recovery_level")
        try:
            if not any(math.isclose(num(target, "target_share_of_recovery_level"), x, abs_tol=1e-9) for x in TARGETS):
                errors.append("target_share_of_recovery_level is not one of Member 1's menu levels")
        except ValueError as exc:
            errors.append(str(exc))
        if params.get("priority") not in PRIORITIES:
            errors.append("priority is not one of Member 1's catalogue options")
        if params.get("workers") not in WORKER_COUNTS:
            errors.append("workers is not one of Member 1's catalogue options")

    try:
        success = num(row.get("pred_success"), "pred_success")
        if not 0 <= success <= 1:
            errors.append("pred_success must be between 0 and 1")
    except ValueError as exc:
        success = None
        errors.append(str(exc))
    try:
        crash = num(row.get("pred_crash"), "pred_crash")
        if not 0 <= crash <= 1:
            errors.append("pred_crash must be between 0 and 1")
    except ValueError as exc:
        crash = None
        errors.append(str(exc))

    consider_other = str(row.get("consider_other_action", "")).lower() == "true"
    warnings = []
    if action_id == NOOP_ACTION_ID:
        decision, selected = "escalate_no_action", None
    else:
        unsafe_reasons = []
        if success is not None and success < MIN_SUCCESS:
            unsafe_reasons.append(f"predicted recovery {success:.1%} is below 80%")
        if consider_other:
            unsafe_reasons.append("Member 1 marked this scenario as requiring a different action")
        if crash is not None and crash > 0:
            unsafe_reasons.append(f"predicted crash probability is {crash:.1%}")
        if params.get("mem_cap", 0) < 0.45:
            unsafe_reasons.append("memory cap is below Member 1's simulator kill-zone boundary 0.45")
        if params.get("cpu_cap", 0) < 0.18:
            unsafe_reasons.append("CPU cap is below Member 1's simulator starvation boundary 0.18")

        if unsafe_reasons:
            warnings.extend(unsafe_reasons)
            errors = [e for e in errors if not any(e.startswith(prefix) for prefix in
                     ("pred_success", "pred_crash", "predicted recovery", "Member 1 marked"))]
            decision, selected = "different_action_review_required", None
            # A safety-filtered alternative can pass only if the selector's own
            # recovery estimate clears the threshold and the hard kill/starve
            # boundaries. Otherwise the valid action is escalation.
            try:
                safe_success = num(row.get("safe_pred_success"), "safe_pred_success")
                safe_action_value = num(row.get("safe_action_id"), "safe_action_id")
                if not safe_action_value.is_integer() or not 0 <= safe_action_value <= NOOP_ACTION_ID:
                    raise ValueError("safe_action_id must be an integer from 0 to 36")
                safe_id = int(safe_action_value)
                safe_params = params_for_action(safe_id, stress)
                safe_ok = (safe_id != NOOP_ACTION_ID and MIN_SUCCESS <= safe_success <= 1
                           and safe_params["mem_cap"] >= 0.45 and safe_params["cpu_cap"] >= 0.18)
                if safe_ok and not errors:
                    decision = "use_safety_filtered_option_for_simulation_review"
                    selected = {"action_id": safe_id, "parameters": safe_params,
                                "pred_success": safe_success, "pred_crash": 0.0}
                else:
                    warnings.append("Safety-filtered option is unavailable or below the 80% recovery threshold; escalate")
            except ValueError as exc:
                errors.append(str(exc))
        elif errors:
            decision, selected = "blocked_invalid", None
        else:
            decision = "eligible_for_simulation_review"
            selected = {"action_id": action_id, "parameters": params,
                        "pred_success": success, "pred_crash": crash}

    if errors and decision == "eligible_for_simulation_review":
        decision, selected = "blocked_invalid", None
    return {
        "schema_version": "1.0",
        "action": "configure_resource_caps" if selected else "escalate_or_review",
        "scenario": scenario,
        "severity": severity,
        "decision": decision,
        "validation_passed": (not errors and decision in ("eligible_for_simulation_review", "use_safety_filtered_option_for_simulation_review", "escalate_no_action")),
        "selected": selected,
        "parameters": selected["parameters"] if selected else None,
        "original_action_id": action_id,
        "original_settings_reconstructed_from_catalogue": expected,
        "bounds_checked": BOUNDS,
        "predicted_outcomes": {
            "success_probability": success,
            "crash_probability": crash,
            "mttr_seconds": row.get("pred_mttr_s"),
            "score": row.get("pred_score"),
            "consider_other_action": consider_other,
            "simulated": True,
        },
        "errors": errors,
        "warnings": warnings,
        "rollback": "If a controlled trial fails, restore the pre-trial configuration; Member 1's simulator counts rollback but does not execute or time it.",
        "execution": "not_performed",
        "human_review_required": True,
        "live_execution_permitted": False,
    }


def audit_all(path: Path) -> dict[str, Any]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    reviews = [audit_row(row, row.get("scenario", ""), row.get("severity", "")) for row in rows]
    counts: dict[str, int] = {}
    for row in reviews:
        counts[row["decision"]] = counts.get(row["decision"], 0) + 1
    keys = [(row.get("scenario"), row.get("severity")) for row in rows]
    return {
        "recommendation_rows": len(rows),
        "unique_scenario_severity_pairs": len(set(keys)),
        "decision_counts": counts,
        "reviews": reviews,
        "live_execution_permitted": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recommended_actions", type=Path)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--severity", choices=sorted(SEVERITIES))
    parser.add_argument("--workload-type")
    parser.add_argument("--intensity", choices=sorted(SEVERITIES))
    parser.add_argument("--trial-log", type=Path)
    parser.add_argument("--proposal", type=Path, help="Optional JSON LLM/human plan to check against the selected settings")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.all:
            if any((args.scenario, args.severity, args.workload_type, args.intensity, args.proposal)):
                raise ValueError("Use --all by itself; do not combine it with a scenario or proposal selector")
            result = audit_all(args.recommended_actions)
        else:
            mapped = WORKLOAD_TO_SCENARIO.get(args.workload_type) if args.workload_type else None
            if args.workload_type and mapped is None:
                raise ValueError(f"Member 1/2 has no mapped scenario for {args.workload_type!r}")
            if args.scenario and mapped and args.scenario != mapped:
                raise ValueError("Scenario conflicts with Member 2's workload map")
            if args.severity and args.intensity and args.severity != args.intensity:
                raise ValueError("Severity conflicts with RCA intensity")
            scenario, severity = args.scenario or mapped, args.severity or args.intensity
            if scenario not in SCENARIOS or severity not in SEVERITIES:
                raise ValueError("Provide a supported scenario/severity or workload-type/intensity pair")
            result = audit_row(match_row(args.recommended_actions, scenario, severity), scenario, severity)
        if args.trial_log:
            result["trial_log_audit"] = audit_trial_log(args.trial_log)
        if args.proposal:
            proposal = json.loads(args.proposal.read_text(encoding="utf-8"))
            result["llm_plan_validation"] = validate_llm_plan(result, proposal)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    rendered = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
