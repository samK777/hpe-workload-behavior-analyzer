# Contributing project work

## How to submit work

1. Choose the matching folder under `team-submissions/<Name>/` and add a short README describing the files and the canonical project area they belong in.
2. Include source code or notebook, report, output tables/figures, dataset version, run settings, random seeds, and evaluation method when available.
3. State whether the work is **completed**, **prototype**, **simulated**, **proposed**, or **pending evidence**. Do not estimate missing numbers.
4. Create a branch and pull request. The integrator will review it, reconcile conflicting results, and move approved files into `src/`, `docs/`, `data/`, or `results/`.
5. Update `docs/team-contributions.md` with the artifact links and verified contribution.

## Recommended experiment report fields

Objective; source dataset and version; rows/columns and sample design; preprocessing and feature selection; method and parameters; split, seed, threshold, and evaluation protocol; results with denominators; figures; interpretation; limitations; reproduction instructions; source and output paths.

## Keep out of the repository

- WhatsApp exports, chat screenshots, personal media, `.DS_Store`, `.venv`, `__pycache__`, credentials, and unrelated files.
- New raw telemetry or process identifiers until the team has checked that public sharing is appropriate.
- Results that cannot be traced to a script, notebook, report, or recorded run.

Keep the README and progress log as summaries. Put technical detail in the stage-specific documentation and link the evidence.
