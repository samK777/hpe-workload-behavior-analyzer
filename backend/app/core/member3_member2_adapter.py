#!/usr/bin/env python3
"""Validate one Member 2 simulated recommendation for a Member 3 review packet."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any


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
MIN_PREDICTED_SUCCESS = 0.80
HORIZON_SECONDS = 120.0


def number(value: Any, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(result):
        raise ValueError(f"{field} must be finite")
    return result


def audit_recommendation(row: dict[str, Any], scenario: str, severity: str) -> dict[str, Any]:
    errors = []
    if scenario not in SCENARIOS:
        errors.append(f"Unsupported Member 2 scenario: {scenario}")
    if severity not in SEVERITIES:
        errors.append(f"Unsupported severity: {severity}")
    if row.get("scenario") != scenario or row.get("severity") != severity:
        errors.append("Selected recommendation does not match the requested scenario and severity")
    if str(row.get("simulated", "")).lower() != "true":
        errors.append("Only recommendations explicitly labeled simulated are accepted")

    params = {}
    for key, (lower, upper) in BOUNDS.items():
        try:
            value = number(row.get(key), key)
            if not lower <= value <= upper:
                errors.append(f"{key}={value:g} is outside Member 2's safe range [{lower:g}, {upper:g}]")
            if key == "workers" and not value.is_integer():
                errors.append("workers must be an integer")
            params[key] = int(value) if key == "workers" and value.is_integer() else value
        except ValueError as exc:
            errors.append(str(exc))

    try:
        success = number(row.get("pred_success"), "pred_success")
        if not 0 <= success <= 1:
            errors.append("pred_success must be between 0 and 1")
    except ValueError as exc:
        success = None
        errors.append(str(exc))
    try:
        mttr = number(row.get("pred_mttr_s"), "pred_mttr_s")
        if not 0 <= mttr <= HORIZON_SECONDS:
            errors.append(f"pred_mttr_s must be between 0 and {HORIZON_SECONDS:g} seconds")
    except ValueError as exc:
        mttr = None
        errors.append(str(exc))

    low_success = success is not None and success < MIN_PREDICTED_SUCCESS
    if low_success:
        errors.append(
            f"Predicted recovery {success:.1%} is below the report's 80% review threshold; "
            "consider a different action instead of approving these settings"
        )

    decision = "eligible_for_simulation_review" if not errors else (
        "different_action_review_required" if low_success and len(errors) == 1 else "blocked_invalid_or_low_success"
    )
    return {
        "schema_version": "1.0",
        "action": "configure_resource_caps",
        "scenario": scenario,
        "severity": severity,
        "parameters": params,
        "bounds_checked": BOUNDS,
        "stress_context": {
            key: row.get(key) for key in ("p_cpu", "p_memory", "p_disk", "p_network")
        },
        "decision": decision,
        "validation_passed": not errors,
        "errors": errors,
        "predicted_outcomes": {
            "success_probability": success,
            "mttr_seconds": mttr,
            "score": row.get("pred_score"),
            "latency": row.get("pred_latency"),
            "resource_cost": row.get("pred_resource_cost"),
            "collateral": row.get("pred_collateral"),
            "source": row.get("source"),
            "method": row.get("method"),
            "simulated": True,
        },
        "rollback": "If the controlled trial fails, restore the pre-trial configuration; rollback timing/effect was not measured by Member 2's simulator.",
        "execution": "not_performed",
        "human_review_required": True,
        "live_execution_permitted": False,
    }


def validate_llm_plan(packet: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """Allow an LLM to explain Member 2's choice, but not change it or execute it."""
    errors = []
    if not packet.get("validation_passed"):
        errors.append("Member 2 recommendation did not pass the deterministic safety gate")
    if not isinstance(plan, dict):
        return {"accepted_for_simulation_review": False,
                "errors": errors + ["LLM plan must be a JSON object"],
                "execution": "not_performed"}
    forbidden = {"command", "shell_command", "api_request", "executable"} & plan.keys()
    if forbidden:
        errors.append("Executable command/API fields are forbidden: " + ", ".join(sorted(forbidden)))
    if plan.get("action") != packet.get("action"):
        errors.append("LLM may not replace the allowlisted Member 2 action")
    if plan.get("parameters") != packet.get("parameters"):
        errors.append("LLM may explain the selected settings but may not change Member 2's bounded values")
    for field in ("rationale", "expected_result", "rollback"):
        if not isinstance(plan.get(field), str) or not plan[field].strip():
            errors.append(f"{field} must be a non-empty string")
    if plan.get("rollback") != packet.get("rollback"):
        errors.append("rollback must match the fixed review packet")
    return {
        "accepted_for_simulation_review": not errors,
        "errors": errors,
        "execution": "not_performed",
        "note": "LLM output can explain the prevalidated recommendation but cannot change parameters or authorize live execution.",
    }


def audit_trial_log(path: Path) -> dict[str, Any]:
    rows = 0
    not_simulated = 0
    out_of_range = 0
    flag_mismatches = 0
    clipped_trials = 0
    clipped_knobs = 0
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            rows += 1
            if str(row.get("simulated", "")).lower() != "true":
                not_simulated += 1
            computed_outside = False
            for key, (lower, upper) in BOUNDS.items():
                try:
                    value = number(row.get(key), key)
                    if not lower <= value <= upper or (key == "workers" and not value.is_integer()):
                        computed_outside = True
                except ValueError:
                    computed_outside = True
            out_of_range += int(computed_outside)
            reported_safe = str(row.get("within_safe_range", "")).lower() == "true"
            flag_mismatches += int(reported_safe == computed_outside)
            try:
                clipped = int(row.get("clipped_settings", 0))
            except (TypeError, ValueError):
                clipped = 0
            clipped_knobs += clipped
            clipped_trials += int(clipped > 0)
    return {
        "rows": rows,
        "all_rows_simulated": not_simulated == 0,
        "rows_not_simulated": not_simulated,
        "rows_outside_safe_range_after_repair": out_of_range,
        "within_safe_range_flag_mismatches": flag_mismatches,
        "trials_with_one_or_more_knobs_clipped_before_simulation": clipped_trials,
        "total_knob_values_clipped_before_simulation": clipped_knobs,
        "interpretation": "The log records simulated trials. Clipping repairs proposed search values before simulation; it is not evidence of live execution or recovery.",
    }


def load_selected_row(path: Path, scenario: str, severity: str) -> dict[str, Any]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        matches = [row for row in csv.DictReader(stream)
                   if row.get("scenario") == scenario and row.get("severity") == severity]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one row for {scenario}/{severity}; found {len(matches)}")
    return matches[0]


def audit_all_recommendations(path: Path) -> dict[str, Any]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    reviews = [audit_recommendation(row, row.get("scenario", ""), row.get("severity", "")) for row in rows]
    decisions = [review["decision"] for review in reviews]
    keys = [(row.get("scenario"), row.get("severity")) for row in rows]
    duplicates = sorted({f"{scenario}/{severity}" for scenario, severity in keys if keys.count((scenario, severity)) > 1})
    return {
        "recommendation_rows": len(rows),
        "unique_scenario_severity_pairs": len(set(keys)),
        "duplicate_pairs": duplicates,
        "eligible_for_simulation_review": decisions.count("eligible_for_simulation_review"),
        "different_action_review_required": decisions.count("different_action_review_required"),
        "blocked_invalid_or_low_success": decisions.count("blocked_invalid_or_low_success"),
        "reviews": reviews,
        "live_execution_permitted": False,
    }


def resolve_scenario(scenario: str | None, severity: str | None,
                     workload_type: str | None, intensity: str | None) -> tuple[str, str]:
    mapped_scenario = WORKLOAD_TO_SCENARIO.get(workload_type) if workload_type else None
    if workload_type and mapped_scenario is None:
        raise ValueError(f"Member 2 has no scenario mapping for workload_type={workload_type!r}")
    if scenario and mapped_scenario and scenario != mapped_scenario:
        raise ValueError("Explicit scenario conflicts with Member 2's workload_type mapping")
    if severity and intensity and severity != intensity:
        raise ValueError("Explicit severity conflicts with the RCA intensity")
    chosen_scenario = scenario or mapped_scenario
    chosen_severity = severity or intensity
    if chosen_scenario not in SCENARIOS:
        raise ValueError("Provide a supported --scenario or mapped --workload-type")
    if chosen_severity not in SEVERITIES:
        raise ValueError("Provide --severity or an RCA --intensity of low, medium, or high")
    return chosen_scenario, chosen_severity


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recommended_settings", type=Path)
    parser.add_argument("--all", action="store_true", help="Audit every recommendation row")
    parser.add_argument("--scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--severity", choices=sorted(SEVERITIES))
    parser.add_argument("--workload-type", help="Map an RCA workload_type using Member 2's SCEN_MAP")
    parser.add_argument("--intensity", choices=sorted(SEVERITIES), help="Use the RCA intensity as the Member 2 severity")
    parser.add_argument("--trial-log", type=Path, help="Optional Member 2 trial log to summarize")
    parser.add_argument("--proposal", type=Path, help="Optional JSON plan from an LLM or human for deterministic checking")
    parser.add_argument("--output", type=Path, help="Optional JSON packet output path")
    args = parser.parse_args()
    try:
        if args.all:
            if any((args.scenario, args.severity, args.workload_type, args.intensity, args.proposal)):
                raise ValueError("Use --all by itself; do not combine it with a scenario or proposal selector")
            packet = audit_all_recommendations(args.recommended_settings)
        else:
            scenario, severity = resolve_scenario(args.scenario, args.severity, args.workload_type, args.intensity)
            row = load_selected_row(args.recommended_settings, scenario, severity)
            packet = audit_recommendation(row, scenario, severity)
        if args.trial_log:
            packet["trial_log_audit"] = audit_trial_log(args.trial_log)
        if args.proposal:
            proposal = json.loads(args.proposal.read_text(encoding="utf-8"))
            packet["llm_plan_validation"] = validate_llm_plan(packet, proposal)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    rendered = json.dumps(packet, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
