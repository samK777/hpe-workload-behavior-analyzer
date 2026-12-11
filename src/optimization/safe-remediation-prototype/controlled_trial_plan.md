# Member 3 controlled-trial plan

## First isolated trial (completed)

Keep this stage inside a disposable, isolated VM or container with an explicit memory limit. Do not run the existing memory generator directly on a personal or production machine: its current `memory_intensive` function can allocate up to 25%, 50%, or 75% of the memory available to the process, and it has no live intensity-change interface.

The action evaluated was **restart a bounded synthetic memory workload at a lower intensity**. The controller ran separate `medium`, `low`, and restore-to-`medium` worker processes; it did not change host or VM settings, or modify the supplied HPE workload runner. This proves the trial controller can run bounded phases and restore its initial test setting. It does not measure interruption to a useful service or live recovery.

The trial used these guardrails:

- Disposable Linux container, 768 MiB hard memory limit, no network, no production credentials, and no user data mounted.
- At least 256 MiB cgroup memory headroom; terminate the stage if less remains.
- Only bounded `low` (16 MiB) and `medium` (32 MiB) worker allocations; `high` is not available in the controller.
- 10 seconds per stage (controller limit is 60 seconds), one worker process at a time, then restore the initial `medium` setting.
- A supervisor timeout must stop the process group and confirm exit. If it cannot confirm exit, stop the trial and require manual cleanup; do not launch a second workload.
- Human approval before the run; the container has no network and cannot execute a production action.

These limits are conservative trial design choices, not universal safe operating thresholds. The VM/container boundary is the final resource backstop; application-level checks alone cannot guarantee containment.

### Trial record contract for future backend integration

The current controller records a unique `trial_id`, environment memory limit, approval, stage timestamps, cgroup memory samples, process exit status, stop reason, and restoration result in `trial_records/latest_trial.json`. A future service-quality trial should add before/during/after application metrics, interruption duration, completed-work count, and swap/CPU measures. Store raw samples as well as summaries. A trial without a clean stop, complete required telemetry, or confirmed restoration is `inconclusive` and must not train or approve the selector.

Suggested lifecycle states for a future backend are `proposed`, `awaiting_approval`, `approved`, `running`, `completed`, `aborted`, `rollback_required`, and `inconclusive`. The backend should make state transitions explicit and persist them; a future frontend can display them without owning safety decisions.

## Aim

Compare a rule-based setting with a constrained choice of synthetic workload intensity for a memory/swap-pressure scenario. This is an offline experiment over controlled workload runs, not a production remediation test.

## Why this is a suitable first scenario

The V3.3 RCA exports include high-confidence records and provisional memory/swap-pressure patterns. The existing workload generator supports repeatable `memory_intensive` runs at low, medium, and high intensity, and the collector records system and process telemetry. These ingredients support a controlled resource-usage experiment. They do not by themselves establish that an application recovered after a live action.

## Trial factors

- Workload: `memory_intensive`.
- Candidate settings: `low`, `medium`, `high` synthetic intensity.
- Repeats: use the same number of runs at each setting; randomize the run order and allow a consistent cooldown.
- Hold constant: machine, software environment, run duration, sample interval, and unrelated background load as far as practical.
- Collect: system memory, available memory, swap, CPU, timestamps, and per-process CPU/memory. Preserve run ID, intensity, and trial number in every record.

## Provisional measures used by the current demo

To make progress without team decisions, the example uses a statistical recovery envelope for swap: matched baseline median plus three robust scales. For the selected RCA record this is approximately 23.01% (15.0 + 3 × 2.66868). CPU and memory are bounded at their physical percentage maximum of 100%. These are demo constraints, not approved operational safety thresholds.

The example's throughput proxy is a simple ordinal score for low/medium/high intensity (50/75/100). It only represents the assumption that higher synthetic workload intensity preserves more workload, not actual application throughput. Projected CPU, memory, and swap outcomes are also illustrative assumptions. They are labeled as such in the scenario JSON.

## Measures still needed for a real evaluation

1. **Operational safety limits:** the current statistical envelope is not a system-level safe limit. Use approved limits before connecting to any real service.
2. **Service-quality measure:** throughput, completed work, or latency. The current collector does not record application throughput or latency. Add a workload-level measure or define a defensible proxy before claiming performance improvement.
3. **Measured recovery:** verify that resources recover while useful workload output continues. A low resource reading alone can mean the workload stopped doing useful work.
4. **Rollback condition:** the prototype records a rollback description, but live rollback timing and success require a harness that changes intensity during a run.

If no service-quality measure is available yet, limit the first result to a resource-usage comparison; do not claim that the optimizer found the best remediation.

## Comparison

- **Rule-based baseline:** when a measured resource limit is crossed, choose the next lower intensity, if one exists; otherwise reject the action and request human review.
- **Constrained selector:** among the measured intensity candidates, choose the highest-throughput candidate that stays inside every approved resource limit. Reject infeasible candidates; never use a weighted penalty to excuse a hard-limit violation.
- **Plan validation:** feed each recommendation through the Member 3 allowlist and parameter validator. Record rejected plans and their reasons.

The supplied HPE runner launches each workload at a fixed intensity for a run. The new trial controller starts and stops separate bounded worker processes; it does not change intensity inside an existing HPE workload process. Therefore the current trial does not measure live within-run recovery time or rollback latency. Report MTTR and rollback performance only after a harness can change intensity during a run and record those events.

## Trial log fields

Record one row per trial with `trial_id`, `run_id`, `machine`, `workload_type`, `intensity`, `order`, `RCA anomaly reference`, `before_metrics`, `during_metrics`, `after_metrics`, `service_quality`, `policy_limits`, `chosen_by` (`rule` or `constrained`), `safety_result`, `recovery_result`, and `rollback_result`.

Keep the original observation rows; calculate summaries from them. Report sample counts, median and spread per intensity, number of infeasible candidates, and the rule-based versus constrained result. Do not treat repeated samples within one run as independent trials.

## Gate before calling this remediation

The experiment becomes a remediation evaluation only after the team defines an action that can be applied in the controlled environment, measures before/after effects for the same run or a defensible paired design, and agrees on recovery criteria. Until then, call it an offline setting-selection prototype.
