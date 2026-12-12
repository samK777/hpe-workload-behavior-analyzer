# Samriddhi Kapoor

The safety layer between a recommended fix and a real machine (optimisation Member 3), and the team's optimisation handoff.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Mac runs for the shared dataset | [`src/collection/`](../../src/collection/) (shared) | completed |
| 6. Optimisation | Member 3: safety rules and the checks on Members 1 and 2 | [code](../../src/optimization/safe_remediation/), [completion report](../../src/optimization/safe_remediation/member3_completion_report.md) | prototype |
| 6. Optimisation | Controlled trial in an isolated container | [plan](../../src/optimization/safe_remediation/controlled_trial_plan.md), [record](../../src/optimization/safe_remediation/trial_records/) | completed |
| 6. Optimisation | Proposal and team handoff | [documents](../../docs/optimization/evidence/) | completed |

## How it works
- **Checks:** two adapters test every recommendation against hard limits on its six settings and an 80% predicted-recovery threshold. For Member 1 they also check that a fix cannot starve or kill the workload, and swap in a safer action when one exists.
- **Plan check:** a language model may explain a fix, but a plan that changes any setting is rejected. Hard limits are filters, never just a lower score.
- **Controlled trial:** previews by default. It runs only in a Linux container with a memory limit and no network, after a named person approves.
- **Handoff:** Member 1's 18-row action table was rebuilt from the script, so both optimisers could be checked the same way.

## Results
- Member 1: 11 of 18 recommendations pass as proposed, 3 with a safer alternative, 4 need a different action.
- Member 2: 13 of 18 pass and 5 need a different action.
- Member 2's 108,000 logged trials audited: no setting was outside its range after repair.
- The container trial went medium → low → medium, finished every stage and restored the starting level. Memory peaked at 60.7 MiB of the 768 MiB allowed.

## In the final system
The backend runs both adapters unchanged. No fix reaches a container until these rules pass it, and anything below 80% waits for a person.

## Limits
- Recommendations are simulated. The trial measured memory use, not recovery of a real service.
- No language model was called.
- The November guide also lists hierarchical clustering + Isolation Forest and RCA under Samriddhi, who has confirmed they are not their work.

## Run it again
```bash
cd src/optimization/safe_remediation
python member3_member1_adapter.py member1_recommended_actions.csv --all --output member1_review_summary.json
```
