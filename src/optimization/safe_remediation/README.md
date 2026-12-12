# Member 3: Safe Automation and Constraint Handling

This is a small, provider-neutral prototype for the assigned LLM planning and constrained-optimization work. It accepts structured RCA evidence, validates a proposed plan against a fixed action allowlist and projected hard limits, and selects the highest-throughput candidate that satisfies every hard resource limit.

## Run the example

From this folder, run:

```sh
python3 member3_prototype.py example_scenario.json
```

The program prints a JSON decision report. It does not call an LLM, run a command, change workload state, or contact a real system. To try a different LLM, provide its structured JSON output in the `llm_proposal` field. The same deterministic checks still apply.

## Controlled trial controller

`member3_controlled_trial.py` is the next step toward automation: it previews a bounded `medium → low → medium` synthetic memory workload trial by default. Its worker allocates fixed 32 MiB/16 MiB blocks and does not call the supplied host-relative memory generator. Execution is intentionally limited to Linux containers with a finite cgroup-v2 memory limit of at most 2 GiB and at least 256 MiB available headroom. It also requires an approver identifier and typed confirmation. The maximum stage length is 60 seconds.

Preview without starting any workload:

```sh
python3 member3_controlled_trial.py
```

`Dockerfile` and `compose.yaml` provide a disposable container configuration: 768 MiB memory limit, no network, read-only root filesystem, 32 MiB temporary filesystem, dropped Linux capabilities, and a process-count limit. The image contains only the trial controller and the Python runtime. Build and preview it with:

```sh
docker compose build
docker compose run --rm trial
```

Execution requires Docker Engine or Docker Desktop with Linux containers running. Keep the command interactive so the confirmation prompt is visible. Start the approved trial with:

```sh
docker compose run --rm trial --execute --approved-by <reviewer-id>
```

The container image was built, the default preview completed, and one user-approved trial ran successfully. The measured summary is in `member3_completion_report.md`; raw cgroup memory samples and stage outcomes are in `trial_records/latest_trial.json`. The preview output is saved in `trial_preview.json`. This result establishes only that this bounded resource-usage trial completed and restored its starting intensity; it does not measure application throughput or establish remediation effectiveness.

## Check Member 2's recommendations

The companion adapter accepts Member 2's `recommended_settings.csv`, checks all six settings against Member 2's exact ranges, and flags simulated recovery below 80% for a different-action review. It can also summarize Member 2's trial log without loading the whole file into memory:

```sh
python3 member3_member2_adapter.py member2_recommended_settings.csv --scenario disk_io_heavy --severity high --trial-log ../../../results/optimization/member2_trial_log.csv
```

To produce one complete review of all 18 Member 2 recommendations and audit the trial log, use:

```sh
python3 member3_member2_adapter.py member2_recommended_settings.csv --all --trial-log ../../../results/optimization/member2_trial_log.csv --output member2_review_summary.json
```

Member 1's learner and Member 2's optimizer are alternative recommendation sources, not consecutive optimizers in one chain. Member 1 selects one of its 36 menu settings (or the no-action/escalate entry); Member 2 searches a continuous bounded configuration space. Member 3 should validate whichever upstream method the experiment is evaluating.

The Member 1 adapter validates its `recommended_actions.csv` output against the catalogue encoding in Member 1's script, the same six hard bounds, the simulator's memory/CPU kill-starve boundaries (memory cap >= 0.45 and CPU cap >= 0.18), predicted crash/recovery values, and the report's `consider_other_action` flag. If the primary recommendation fails those checks, it considers the safety-filtered entry only when that entry also meets the 80% predicted-recovery threshold; otherwise it escalates:

```sh
python3 member3_member1_adapter.py member1_recommended_actions.csv --all --trial-log /path/to/trial_log_member1.csv --output member1_review_summary.json
```

For one case, add `--proposal /path/to/llm_plan.json` to verify that the explanation keeps the selected settings unchanged.

For an individual scenario, use `--workload-type` and `--intensity` to select the matching scenario/severity. Normal and GPU-intensive workloads are unsupported by Member 1's six-scenario simulator and are rejected.

The adapter creates a validation packet only. A recommendation that passes is eligible for simulation review, not live execution. The 80% review threshold follows Member 2's report, which identifies five scenarios below that predicted recovery level as cases where a different action should be considered. To select the row directly from RCA fields, pass `--workload-type` and `--intensity`; the mapping follows Member 2's `SCEN_MAP`. Normal and GPU workloads have no Member 2 scenario and are rejected. To check an LLM or human explanation against the recommendation, add `--proposal /path/to/proposal.json`; the adapter rejects changes to Member 2's settings.

## What is implemented

- A versioned input contract using RCA fields such as score, high-confidence label, provisional cause, context, metrics, and feature evidence.
- A narrow allowlist containing one simulation-only action: `set_synthetic_intensity` with `low`, `medium`, or `high` as its only parameter.
- Fail-closed checks for confidence, execution mode, required evidence, action names, parameter values, evidence references, and free-form command/API fields.
- The proposal validator also rejects a proposed setting if its matching projected outcome exceeds a hard limit or no outcome is supplied.
- A finite constrained optimizer that maximizes a throughput proxy after rejecting any candidate that exceeds the policy's CPU, memory, or swap limits. Safety constraints are hard filters, not score penalties.
- A simple baseline that holds the current intensity if it is within limits or tries one lower level if a current limit is exceeded. The baseline and optimizer both use the same candidate outcome input.
- A JSON decision record that distinguishes proposal validation and candidate selection from actual execution or measured recovery.
- An adapter for Member 2's six settings (`cpu_cap`, `mem_cap`, `io_cap`, `net_cap`, `workers`, `priority`) and their stated bounds.
- A low-success review gate: recommendations below 80% predicted recovery are blocked for a different-action review, following Member 2's report.
- Optional audit of the Member 2 trial log, including simulated-row count, any post-repair range violations, clipped trials, and clipped knob values.
- A Member 1 adapter that checks the selected menu action against its stress context, parameter ranges, low-success escalation flag, and safety-filtered fallback.

## Important limits

The example's RCA score, workload, machine, timestamp, raw telemetry, provisional candidate, feature baselines, and robust deviations come from a high-confidence record in the supplied RCA V3.3 exports. The RCA itself marks cause confidence as candidate-only. The low/medium/high projected outcomes and throughput scores are invented demonstration values, not measurements from the RCA CSVs; the swap recovery envelope is baseline median plus three robust scales, used as a statistical demo rule rather than an operational safety limit. These assumptions do not establish remediation effectiveness. Replace them with measured results from a controlled test harness before reporting experimental results.

The Member 2 integration fixture is copied from the `disk_io_heavy` / `high` row in `recommended_settings.csv`. Its predicted success, recovery time, score, and settings are all simulated outputs. The adapter preserves the Member 2 bounds and marks every recommendation as not executed. It also preserves Member 2's distinction between the search algorithm (`method`) and whether the final recommendation came from search or the formula rule (`source`).

The original Member 1 `recommended_actions.csv` was not attached. I rebuilt its 18-row recommendation table from the supplied Member 1 script and Member 2 inputs using the report's 3,600-incident recommendation run and seed 777. The rebuilt table is saved here as `member1_recommended_actions.csv`, and its row-by-row Member 3 review is in `member1_review_summary.json`. The Member 1 report marks all results as simulated and notes that rollback is counted, not acted out. The Member 1 full trial log was not supplied or regenerated.

The current V3.3 RCA output supplies provisional causes and anomaly evidence; it does not contain post-remediation outcomes. The existing collector records system and process metrics, but this prototype does not yet join those time series to V3.3 anomaly records or apply actions to the workload runner.

## LLM integration boundary

The `llm_proposal` object is the interface boundary. An LLM may draft `action`, `parameters`, `rationale`, `expected_result`, `rollback`, and `evidence_ids`. It must not provide executable commands. The deterministic validator owns the allowlist and rejects unsupported actions or values, and also checks that the matching projected outcome satisfies all hard limits. In the example, the medium-intensity proposal is rejected because its illustrative projected swap value exceeds the demo recovery envelope; the optimizer selects the low-intensity candidate. No system action is executed. No model provider or credentials were specified, so provider-specific API wiring is intentionally left as a later adapter.

## Next project decisions

1. Agree with the RCA teammate on a stable input schema and evidence IDs.
2. Decide the controlled environment and which simulated action can actually be applied and reversed.
3. Approve hard parameter limits and scenario-specific recovery criteria.
4. Replace illustrative candidate projections with measurements from repeated controlled trials.
5. Add the selected LLM provider adapter only after the JSON contract and safety gate are agreed.
6. Compare the LLM-assisted plan and constrained selection with a simple rule-based baseline; report success, resource use, safety rejections, and rollback outcomes.
