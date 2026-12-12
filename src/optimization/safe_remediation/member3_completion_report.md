# Member 3 completion report

## Status

The simulation-stage Member 3 prototype is complete for reviewing either upstream recommendation source. Member 1's bandit learner and Member 2's configuration optimizer are parallel alternatives; Member 3 validates the selected source's proposal before any experiment considers it. A restricted Linux container image for the first bounded trial has also been built, and its no-execution preview completed successfully.

## What Member 3 now does

- Checks Member 1's menu-based recommendations and Member 2's six-parameter recommendations against their allowed formats and hard bounds.
- Applies an 80% predicted-recovery review threshold. Lower-scoring recommendations are sent for a different-action review rather than treated as ready.
- For Member 1, checks the simulator's CPU and memory kill/starve boundaries and uses an eligible safety-filtered alternative when available.
- Checks structured planner explanations without allowing them to change the upstream recommendation or introduce free-form commands.
- Produces review records only. Nothing is executed against a real workload.

## Review results

| Source | Reviewed | Eligible as proposed | Safety-filtered alternative | Different-action review |
|---|---:|---:|---:|---:|
| Member 1 | 18 | 11 | 3 | 4 |
| Member 2 | 18 | 13 | — | 5 |

Member 2's supplied trial log contains 108,000 simulated trials. The adapter found no out-of-range settings after the source script's repair step; 8,101 trial rows had at least one clipped setting (9,101 clipped setting values total). These are audit counts from the supplied simulation, not evidence of real-world safety or effectiveness.

## First isolated trial result

The bounded container trial completed on 2026-12-09 with user approval. It ran the `medium → low → medium` synthetic memory stages inside a network-disabled Linux container capped at 768 MiB. All three child processes exited successfully, each stage reached its planned end, the 256 MiB headroom rule was not breached, and the original medium intensity was restored. Peak total cgroup memory was 60.6 MiB during the first medium stage, 44.6 MiB during low, and 60.7 MiB during the restoration stage. These values include container/runtime overhead and come from one short trial. The trial measured resource usage only; it did not measure application throughput, service recovery, or remediation efficacy. Raw samples and timestamps are in `trial_records/latest_trial.json`.

## Package files

- `member3_member1_adapter.py` and `member3_member2_adapter.py`: recommendation checks for each upstream method.
- `member1_recommended_actions.csv` and `member2_recommended_settings.csv`: recommendation tables used for the review.
- `member1_review_summary.json` and `member2_review_summary.json`: row-level review decisions and Member 2 trial-log audit.
- `member1_plan_validation.json` and the two `*_llm_plan_example.json` files: examples of validating structured planner output.
- `controlled_trial_plan.md`: completed bounded trial details and the next measurement requirements.
- `member3_prototype.py`, `example_scenario.json`, and `llm_planner_prompt.md`: RCA-to-plan demonstration and provider-neutral prompt contract.

## What remains before real automation

This is not production automation. Member 1 and Member 2 recommendations remain simulation outputs. No LLM provider was called, and no production or HPE workload was changed. The one isolated trial measured only the resource use of a bounded synthetic worker; it restored its starting intensity, but did not measure application recovery, rollback latency, or service quality. Before evaluating remediation, the team needs repeated controlled trials with application-level work/latency metrics and agreed recovery criteria. Before any live use, it also needs an explicitly authorized execution interface and tested rollback mechanisms. RAG is not needed for this constraint-validation layer; it could be considered separately if the project later needs retrieval of runbooks or historical incidents.
