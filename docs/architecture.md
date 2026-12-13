# Architecture

The project has two halves. The **study** works on recorded data and decides which methods are good enough. The **service** runs the chosen methods on a live machine.

```mermaid
flowchart TB
    subgraph Study [Study: recorded data]
        A[Workload generators and collector] --> B[Shared dataset]
        B --> C[Three classifiers]
        B --> D[Anomaly detectors]
        D --> E[Root-cause tables]
        B --> F[Two optimisers in a simulator]
        F --> G[Safety rules]
    end
    subgraph Service [Service: live machine]
        H[One reading per second] --> I[Diagnose]
        I --> J[Explain the cause]
        J --> K[Find a fix]
        K --> L{Passes the safety rules?}
        L -- no --> M[A person decides]
        L -- yes --> N[Apply to the test container]
        N --> O{Recovered?}
        O -- yes --> P[Keep]
        O -- no --> Q[Undo]
        R[A typed question] --> S[Language model: what is wanted?]
        S --> I
        S -. a button .-> K
    end
    C --> I
    D --> I
    E --> J
    F --> K
    G --> L
```

## Parts of the service

| Part | What it uses from the study | Code |
|---|---|---|
| Reading the machine | the shared collector and feature code | `backend/app/services/telemetry.py`, `features.py` |
| Diagnosis | Random Forest and Isolation Forest raise the alarm; the other detectors are shown next to them | `diagnosis.py`, `windows_model.py`, `team_detectors.py` |
| Root cause | comparison of each reading with its usual level | `root_cause.py` |
| Finding a fix | learned actions and the settings search | `optimiser.py` |
| Safety | hard limits and the 80% predicted-recovery rule | `safety.py` |
| Applying and undoing | Docker limits, measured before and after | `containers.py`, `remediation.py` |
| Questions in plain words | a small language model trained on example sentences; it knows English, Hindi and Hinglish | `language.py`, `assistant.py`, `texts.py` |
| Free questions and other languages | Groq, online, through a small Supabase function that holds the key | `online.py`, `supabase/functions/answer` |
| History | Supabase, or memory when no key is set | `backend/app/db.py` |

The service loads the scripts in `src/` directly, so there is one copy of each method. Its tests run on Linux and Windows for every change.

## Design choices
- **Classification and anomaly detection are separate.** One says what kind of load this is, the other whether it looks unusual.
- **Safety comes before every fix.** A fix that does not pass is never applied, and a person decides.
- **Every fix can be undone.** The earlier limits are saved first and restored if stress does not fall.
- **Asking never changes anything.** A question returns an answer and, when there is something to do, a button. A misunderstood sentence cannot start or fix anything.
- **The online AI decides nothing.** It only handles words: it answers from the measured facts and cannot start, fix or stop anything. What is wrong comes from measurements and the team's models. A sentence with a number that nobody measured is left out.
- **Only its own containers.** The service never changes other programs on the machine.

## Next
Recovery tests on real applications, and a login for use beyond one computer.
