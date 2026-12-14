# Labelled fault test on a Windows laptop (one command, about 75 minutes)

Measures how well the anomaly detectors and the classifier really do, using known faults.
It only records readings: no dataset, model or system setting is changed.

Before: close heavy apps, plug the laptop in, keep it connected to Wi-Fi (not a phone hotspot).
The test downloads up to about 840 MB for the network fault. If Windows marks the connection as metered, that step is skipped.

Open PowerShell, paste this, press Enter, and leave the laptop alone:
```
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/backend/eval/run_windows.ps1 | iex"
```

What happens by itself:
1. Finds Python (if missing, downloads a private copy of Python 3.12; nothing is installed on the laptop) and installs packages in `%USERPROFILE%\hpe-fault-test` only.
2. Sends one tiny file to Supabase to see whether uploading works. If it does not, the test is not started and the reason is shown.
3. Runs 13 steps with the team's generators (network: a real download from Cloudflare's public speed-test server,
   because Windows does not count traffic that stays inside the laptop), each 2 min quiet, 2 min load, 1 min recovery, with a checkpoint and
   time left after every step:
   round 1 at medium: cpu, memory, disk, network, bursty, stress, plus a "normal" everyday-use control;
   round 2 at high: the same six faults in reverse order. Readings are saved every second.
4. Uploads round 1 as soon as it ends, and everything at the end (unique names, retried up to 6 times).
5. Trains the team models on the laptop, scores the run, uploads the results page and opens it.
6. Ends with FINISHED SUCCESSFULLY, or FINISHED WITH PROBLEMS plus the reason for each problem.

If a step fails, it is tried once more after 30 s; if it fails again, the reason is recorded, the step is skipped and
the test goes on. If the test stops early, whatever was collected is kept (file ends in `_partial`) and uploaded.
A log is kept in `%USERPROFILE%\hpe-fault-test\run_log.txt`.
