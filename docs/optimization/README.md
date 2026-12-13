# Optimization and safe remediation

| Part | Files |
|---|---|
| Member 1, learned actions (Avichal) | `src/optimization/learned_actions/` (`member1_rl_bandits.py`, `tune_hyperparameters.py`), `evidence/member1-rl-bandits-report.pdf`, `src/optimization/safe_remediation/member1_recommended_actions.csv` |
| Member 2, configuration search (Ujjwal) | `src/optimization/config_optimizer/`, `evidence/member2-config-optimization-report.pdf`, `results/optimization/member2_trial_log.csv` |
| Member 3, safety rules (Samriddhi) | `src/optimization/safe_remediation/` |
| All three, connected and applied to test containers | `backend/` |

## The three parts
All three share the same 18 cases (6 scenarios × low, medium, high) and the same six settings: `cpu_cap`, `mem_cap`, `io_cap`, `net_cap` (0.10–1.00), `workers` (1–16) and `priority` (0–1). Members 1 and 2 are two ways to pick a fix; Member 3 checks whichever is used. All results here are simulated.

| | Member 1 (Avichal) | Member 2 (Ujjwal) | Member 3 (Samriddhi) |
|---|---|---|---|
| Question | Which action from a menu? | Which exact settings? | Is it safe to try? |
| Method | Bandits (epsilon-greedy, UCB1, Thompson sampling, LinUCB, linear Thompson) and Q-learning choosing from a menu of 36 settings plus "do nothing and escalate" | Bayesian optimisation and a genetic algorithm, compared with random search and two rules | Hard limits, 80% predicted-recovery threshold, safer alternative, approval |
| Evidence | 100 trials × 20 seeds per case; a shared agent over 1,800 incidents; 3,600 incidents per final recommendation | 108,000 simulated trials; 150 per final recommendation | all 36 recommendations reviewed; one container trial |
| Result | 11 of 18 pass, 3 with a safer alternative, 4 need a different action | 13 of 18 pass, 5 need a different action | neither optimiser is used without these checks |

Both optimisers find the same hard cases: memory pressure and mixed load at medium and high strength.

<details>
<summary>Member 1 study settings and results</summary>

- Same 18 scenarios, noise, score and "recovered" rule as Member 2, imported unchanged from Member 2's `member2_config_optimizer.py`. Regret is the distance from the best settings Member 2's large search found.
- Menu: cap target (stress lands at 0.3, 0.5, 0.7 or 0.9 of the recovery level) × priority (0.1, 0.4, 0.7) × workers (2, 4, 8) = 36 settings, plus "do nothing and escalate". Safety-filtered variants drop entries that take memory below 45% or CPU below 18%.
- Three experiments: (A) one problem at a time, 100 trials × 20 seeds; (B) one shared agent over 1,800 incidents, 20 seeds; (C) a problem type never seen in training, 10 seeds.
- Learner settings were tuned with `tune_hyperparameters.py` on seeds 500000+, kept apart from the study's seeds.
- Regret after 100 trials (A, lower is better): epsilon-greedy 0.046, UCB1 0.062, Thompson sampling 0.075, Q-learning 0.107; formula rule 0.126, Bayesian optimisation 0.178. Recovery: epsilon-greedy 88.0%, formula rule 82.6%, cap-to-50% rule 26.5%.
- The menu does most of the work: a random menu entry gives 0.298, the best single entry in hindsight 0.038. The learners and Member 2's searches use different search spaces, so this does not show that bandits beat Bayesian optimisation in general.
- Shared agent (B): LinUCB 0.036 against 0.046 for context-free UCB1 after 1,800 incidents (paired Wilcoxon p = 0.0012). On an unseen problem type (C), UCB1 averages 0.074 against 0.126 for the formula rule, but is worse on memory pressure and multi resource.
- The safety filter brings crashes during the search from 12.8% to 0.0%, but escalates on the four hard cases, raising regret from 0.062 to 0.331.
- `PYTHONPATH=src/optimization/config_optimizer python src/optimization/learned_actions/member1_rl_bandits.py --recommended src/optimization/safe_remediation/member2_recommended_settings.csv --member2-log results/optimization/member2_trial_log.csv --out results_rerun` (add `--quick` for a short run).
</details>

<details>
<summary>Member 2 study settings and results</summary>

- Main study: 20 seeds × 100 trials per method. Robustness checks with doubled noise and with collateral-heavy weights, 10 seeds each.
- Score weights: time 0.30, latency 0.25, resource 0.20, collateral 0.25. Recovered means the worst stress is below 0.30 within 120 s.
- Regret (lower is better): formula rule 0.126, Bayesian optimisation 0.178, genetic algorithm 0.185, random search 0.216.
- Recovery rate: formula rule 82.6%, Bayesian optimisation 78.1%, cap-to-50% rule 26.5%.
- `python src/optimization/config_optimizer/member2_config_optimizer.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv` (add `--quick` for a short run).
</details>

## Proposal

`evidence/optimization-proposal.docx` describes six candidate techniques assigned across three members: Q-learning and contextual bandits; Bayesian optimization and genetic algorithms; and an LLM planning layer with constrained optimization. The table above shows what was built.

## Safety prototype and trial

`src/optimization/safe_remediation/` contains a deterministic validator, adapters for two recommendation sources, simulated review records, a bounded trial controller, container configuration, and trial records. Its README and completion report say:

- Recommendation outputs are simulated; passing validation means eligible for simulation review, not live execution.
- No LLM provider was called and no production or HPE workload was changed.
- One bounded, network-disabled container trial ran a synthetic memory worker through medium → low → medium and measured container memory use and restoration.
- The trial did not measure application throughput, service recovery, remediation efficacy, rollback latency, or service quality.

The next step is repeated controlled trials, application-level service-quality measures, predefined recovery criteria, and a tested authorized execution/rollback interface.
