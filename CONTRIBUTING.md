# Contributing

1. Create a branch from `main`.
2. Put each file in the folder for its stage, once:

| File | Folder |
|---|---|
| code or notebook | `src/<stage>/`, or `src/anomaly_detection/<method>/` for a detector |
| report (PDF, Word) | `docs/<stage>/evidence/` |
| output tables | `results/<stage>/<method>/` |
| datasets | `data/`, described in `data/README.md` |

3. Add it to `team-submissions/<Your-Name>/README.md`, keeping the sections every page shares.
4. Open a pull request. Someone else on the team checks it before it is merged.

Use names without spaces. Read the dataset from `data/processed/` with a path relative to the script, not one from your own machine.

The backend uses the scripts in `src/collection/`, `src/preprocessing/`, `src/anomaly_detection/gmm/` and `src/optimization/` directly. If you change one, the backend's tests on your pull request tell you whether it still works.

## In a report
Objective; dataset version; rows and columns used; preprocessing and features; method and parameters; split, seed and threshold; results with denominators; limitations; how to run it again. State whether the work is **completed**, **prototype**, **simulated**, **proposed** or **pending evidence**. Do not estimate missing numbers.

## Keep out of the repository
- Chat exports, personal media, `.DS_Store`, `.venv`, `__pycache__`, credentials.
- New raw telemetry or process identifiers until the team has agreed they may be public.
- Results that cannot be traced to a script, report or recorded run.
