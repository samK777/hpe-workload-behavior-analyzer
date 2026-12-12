# Optimization and safe remediation

| Part | Files |
|---|---|
| Member 1, learned actions (Avichal) | `src/optimization/safe_remediation/member1_recommended_actions.csv` |
| Member 2, configuration search (Ujjwal) | `src/optimization/config_optimizer/`, `evidence/member2-config-optimization-report.pdf`, `results/optimization/member2_trial_log.csv` |
| Member 3, safety rules (Samriddhi) | `src/optimization/safe_remediation/` |
| All three, connected and applied to test containers | `backend/` |

## Proposal

`evidence/optimization-proposal.docx` describes six candidate techniques assigned across three members: Q-learning and contextual bandits; Bayesian optimization and genetic algorithms; and an LLM planning layer with constrained optimization. Treat these as proposed until supported by implementation and trial evidence.

## Supplied prototype and trial

`src/optimization/safe_remediation/` contains a deterministic validator, adapters for two recommendation sources, simulated review records, a bounded trial controller, container configuration, and trial records. Its README and completion report say:

- Recommendation outputs are simulated; passing validation means eligible for simulation review, not live execution.
- No LLM provider was called and no production or HPE workload was changed.
- One bounded, network-disabled container trial ran a synthetic memory worker through medium → low → medium and measured container memory use and restoration.
- The trial did not measure application throughput, service recovery, remediation efficacy, rollback latency, or service quality.

Keep these caveats visible in any summary. Before claiming remediation effectiveness, the team needs repeated controlled trials, application-level service-quality measures, predefined recovery criteria, and a tested authorized execution/rollback interface.
