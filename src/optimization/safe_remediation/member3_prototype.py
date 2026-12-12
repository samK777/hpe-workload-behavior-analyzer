#!/usr/bin/env python3
"""Offline Member 3 prototype: validate plans and select feasible simulated settings.

This program never executes an action. Its candidate outcomes are supplied by a
controlled simulator (the included example is illustrative only).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


ACTION_CATALOGUE = {
    "set_synthetic_intensity": {
        "description": "Set the intensity of a synthetic workload in the simulator.",
        "parameters": {"intensity": {"type": "enum", "values": ["low", "medium", "high"]}},
        "environments": ["simulation"],
        "rollback": "Restore the workload intensity recorded before the trial.",
    }
}


class InputError(ValueError):
    """Raised when required structured input is missing or malformed."""


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InputError(f"{label} must be a finite number")
    return float(value)


def _require_fields(obj: dict[str, Any], fields: set[str], label: str) -> None:
    missing = fields - obj.keys()
    if missing:
        raise InputError(f"{label} is missing fields: {', '.join(sorted(missing))}")


def validate_scenario(scenario: dict[str, Any]) -> list[str]:
    """Fail closed on missing RCA context, undefined limits, or non-simulation mode."""
    if scenario.get("schema_version") != "1.0":
        raise InputError("schema_version must be '1.0'")
    if scenario.get("execution_mode") != "simulation":
        raise InputError("This prototype accepts simulation mode only")
    if scenario.get("current_intensity") not in ("low", "medium", "high"):
        raise InputError("current_intensity must be low, medium, or high")

    rca = scenario.get("rca")
    policy = scenario.get("policy")
    if not isinstance(rca, dict) or not isinstance(policy, dict):
        raise InputError("rca and policy must be JSON objects")
    _require_fields(rca, {"anomaly_id", "source", "anomaly_score", "high_confidence",
                          "provisional_cause", "evidence_confidence", "workload_type", "machine", "timestamp",
                          "evidence", "metrics"}, "rca")
    score = _finite_number(rca["anomaly_score"], "rca.anomaly_score")
    if not 0 <= score <= 1:
        raise InputError("rca.anomaly_score must be between 0 and 1")
    if rca["high_confidence"] is not True:
        raise InputError("No plan is accepted unless the RCA record is marked high_confidence")
    if not isinstance(rca["evidence_confidence"], str) or not rca["evidence_confidence"].strip():
        raise InputError("rca.evidence_confidence must preserve the RCA team's confidence wording")
    if not isinstance(rca["evidence"], list) or not rca["evidence"]:
        raise InputError("rca.evidence must contain at least one evidence record")
    evidence_ids = []
    for index, evidence in enumerate(rca["evidence"]):
        if not isinstance(evidence, dict):
            raise InputError(f"rca.evidence[{index}] must be an object")
        _require_fields(evidence, {"id", "feature", "value", "baseline_median", "signed_deviation"},
                        f"rca.evidence[{index}]")
        evidence_ids.append(str(evidence["id"]))
    if len(evidence_ids) != len(set(evidence_ids)):
        raise InputError("rca.evidence IDs must be unique")

    metrics = rca["metrics"]
    if not isinstance(metrics, dict):
        raise InputError("rca.metrics must be an object")
    for name in ("cpu_percent", "memory_percent", "swap_percent"):
        value = _finite_number(metrics.get(name), f"rca.metrics.{name}")
        if not 0 <= value <= 100:
            raise InputError(f"rca.metrics.{name} must be between 0 and 100")

    _require_fields(policy, {"max_cpu_percent", "max_memory_percent", "max_swap_percent"}, "policy")
    for name in ("max_cpu_percent", "max_memory_percent", "max_swap_percent"):
        value = _finite_number(policy[name], f"policy.{name}")
        if not 0 < value <= 100:
            raise InputError(f"policy.{name} must be greater than 0 and at most 100")
    return evidence_ids


def validate_plan(scenario: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    """Validate an LLM or human proposal against the fixed allowlist and evidence."""
    evidence_ids = validate_scenario(scenario)
    errors: list[str] = []
    if not isinstance(plan, dict):
        return {"accepted": False, "errors": ["proposal must be a JSON object"]}

    forbidden = {"command", "shell_command", "api_request", "executable"} & plan.keys()
    if forbidden:
        errors.append("Free-form commands or API requests are not accepted: " + ", ".join(sorted(forbidden)))

    action = plan.get("action")
    spec = ACTION_CATALOGUE.get(action)
    if spec is None:
        errors.append(f"Action is not allowlisted: {action!r}")
    else:
        if scenario["execution_mode"] not in spec["environments"]:
            errors.append("Action is not permitted in this execution mode")
        params = plan.get("parameters")
        if not isinstance(params, dict):
            errors.append("parameters must be a JSON object")
        else:
            allowed_params = spec["parameters"]
            if set(params) != set(allowed_params):
                errors.append(f"Parameters must be exactly: {', '.join(sorted(allowed_params))}")
            else:
                for name, param_spec in allowed_params.items():
                    if params[name] not in param_spec["values"]:
                        errors.append(f"parameters.{name} must be one of {param_spec['values']}")
        if plan.get("rollback") != spec["rollback"]:
            errors.append("rollback must match the action catalogue's approved rollback wording")

    required = {"rationale", "expected_result", "rollback", "evidence_ids"}
    missing = required - plan.keys()
    if missing:
        errors.append("Proposal is missing fields: " + ", ".join(sorted(missing)))
    for name in ("rationale", "expected_result", "rollback"):
        if name in plan and (not isinstance(plan[name], str) or not plan[name].strip()):
            errors.append(f"{name} must be a non-empty string")
    cited = plan.get("evidence_ids")
    if not isinstance(cited, list) or not cited:
        errors.append("evidence_ids must be a non-empty list")
    elif any(str(item) not in evidence_ids for item in cited):
        errors.append("Proposal cites evidence IDs that are absent from the RCA input")

    # A structurally valid proposal is still unsafe if its matching candidate
    # projection violates a hard limit or no outcome is available to check.
    if spec is not None and isinstance(plan.get("parameters"), dict):
        outcomes = scenario.get("candidate_outcomes", [])
        match = next((item for item in outcomes
                      if isinstance(item, dict)
                      and item.get("action") == action
                      and item.get("parameters") == plan["parameters"]), None) if isinstance(outcomes, list) else None
        if match is None:
            errors.append("No candidate outcome is available to validate this action and parameter set")
        else:
            projected = match.get("projected_metrics", {})
            if not isinstance(projected, dict):
                errors.append("Matching candidate projected_metrics must be an object")
            else:
                for metric, limit_key in (("cpu_percent", "max_cpu_percent"),
                                          ("memory_percent", "max_memory_percent"),
                                          ("swap_percent", "max_swap_percent")):
                    try:
                        value = _finite_number(projected.get(metric), f"proposal projection.{metric}")
                        if not 0 <= value <= scenario["policy"][limit_key]:
                            errors.append(f"Proposed setting violates hard limit: {metric}={value:g}, "
                                          f"limit={scenario['policy'][limit_key]:g}")
                    except InputError as exc:
                        errors.append(str(exc))

    return {
        "accepted": not errors,
        "errors": errors,
        "execution": "not_performed",
        "reason": "This prototype validates proposals only; it never executes actions.",
    }


def optimize_candidates(scenario: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Maximize throughput proxy subject to hard resource limits; infeasible candidates are rejected."""
    validate_scenario(scenario)
    policy = scenario["policy"]
    feasible: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for index, candidate in enumerate(candidates):
        reasons = []
        if candidate.get("action") not in ACTION_CATALOGUE:
            reasons.append("action is not allowlisted")
        params = candidate.get("parameters")
        if not isinstance(params, dict) or set(params) != {"intensity"} or params.get("intensity") not in ("low", "medium", "high"):
            reasons.append("parameters are outside the allowed intensity values")
        projected = candidate.get("projected_metrics")
        if not isinstance(projected, dict):
            reasons.append("projected_metrics must be an object")
            projected = {}
        for metric, limit_key in (("cpu_percent", "max_cpu_percent"),
                                  ("memory_percent", "max_memory_percent"),
                                  ("swap_percent", "max_swap_percent")):
            try:
                value = _finite_number(projected.get(metric), f"candidate[{index}].{metric}")
                if not 0 <= value <= 100:
                    reasons.append(f"{metric} is outside 0..100")
                elif value > policy[limit_key]:
                    reasons.append(f"{metric} {value:g} exceeds hard limit {policy[limit_key]:g}")
            except InputError as exc:
                reasons.append(str(exc))
        try:
            score = _finite_number(candidate.get("throughput_proxy"), f"candidate[{index}].throughput_proxy")
            if not 0 <= score <= 100:
                reasons.append("throughput_proxy must be between 0 and 100")
        except InputError as exc:
            score = float("nan")
            reasons.append(str(exc))
        if candidate.get("outcome_source") not in ("illustrative_assumption", "measured_trial"):
            reasons.append("outcome_source must be illustrative_assumption or measured_trial")

        if reasons:
            rejected.append({"candidate": candidate, "reasons": reasons})
        else:
            feasible.append({**candidate, "throughput_proxy": score})

    selected = max(feasible, key=lambda item: item["throughput_proxy"]) if feasible else None
    return {
        "objective": "maximize throughput_proxy",
        "constraints": {
            "cpu_percent_at_most": policy["max_cpu_percent"],
            "memory_percent_at_most": policy["max_memory_percent"],
            "swap_percent_at_most": policy["max_swap_percent"],
        },
        "selected_candidate": selected,
        "feasible_count": len(feasible),
        "rejected_candidates": rejected,
        "execution": "not_performed",
        "outcome_source": (selected.get("outcome_source") if selected else None),
        "interpretation": "A measured_trial label means controlled-trial metrics were supplied; this selector does not establish causality or verify recovery.",
    }


def rule_based_baseline(scenario: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Hold the current setting if safe; otherwise try exactly one lower intensity."""
    validate_scenario(scenario)
    policy = scenario["policy"]
    current = scenario["current_intensity"]
    current_metrics = scenario["rca"]["metrics"]
    over_limit = any(
        current_metrics[metric] > policy[limit]
        for metric, limit in (("cpu_percent", "max_cpu_percent"),
                              ("memory_percent", "max_memory_percent"),
                              ("swap_percent", "max_swap_percent"))
    )
    levels = ["low", "medium", "high"]
    target = levels[max(0, levels.index(current) - (1 if over_limit else 0))]
    match = next((candidate for candidate in candidates
                  if candidate.get("action") == "set_synthetic_intensity"
                  and candidate.get("parameters") == {"intensity": target}), None)
    if match is None:
        return {"selected_candidate": None,
                "reason": f"No measured candidate exists for the baseline setting {target!r}.",
                "execution": "not_performed"}

    reasons = []
    projected = match.get("projected_metrics", {})
    for metric, limit_key in (("cpu_percent", "max_cpu_percent"),
                              ("memory_percent", "max_memory_percent"),
                              ("swap_percent", "max_swap_percent")):
        try:
            value = _finite_number(projected.get(metric), f"baseline.{metric}")
            if not 0 <= value <= policy[limit_key]:
                reasons.append(f"{metric} is above the hard limit")
        except InputError as exc:
            reasons.append(str(exc))
    return {
        "rule": "hold current intensity when within limits; otherwise reduce one level",
        "current_intensity": current,
        "selected_candidate": match if not reasons else None,
        "rejected_reasons": reasons,
        "execution": "not_performed",
    }


def run(scenario: dict[str, Any]) -> dict[str, Any]:
    evidence_ids = validate_scenario(scenario)
    proposal = scenario.get("llm_proposal", {})
    outcomes = scenario.get("candidate_outcomes", [])
    if not isinstance(outcomes, list):
        raise InputError("candidate_outcomes must be a list")
    return {
        "schema_version": "1.0",
        "anomaly_id": scenario["rca"]["anomaly_id"],
        "evidence_ids_received": evidence_ids,
        "proposal_validation": validate_plan(scenario, proposal),
        "rule_based_baseline": rule_based_baseline(scenario, outcomes),
        "constrained_optimization": optimize_candidates(scenario, outcomes),
        "disclaimer": "Illustrative simulation only. No system action was executed and no real recovery was verified.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path, help="Path to a scenario JSON file")
    parser.add_argument("--output", type=Path, help="Optional path for the JSON decision report")
    args = parser.parse_args()
    try:
        scenario = json.loads(args.scenario.read_text(encoding="utf-8"))
        report = run(scenario)
    except (OSError, json.JSONDecodeError, InputError) as exc:
        parser.error(str(exc))
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
