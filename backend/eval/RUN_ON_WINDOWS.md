# Labelled fault test on a Windows laptop (one command, about 75 minutes)

Measures how well the anomaly detectors and the classifier really do, using known faults.
It only records readings: no dataset, model or system setting is changed.

Before: close heavy apps, plug the laptop in, keep it connected to Wi-Fi (not a phone hotspot).
The test downloads up to about 840 MB for the network fault. If Windows marks the connection as metered, that step is skipped.

Open PowerShell, paste this, press Enter, and leave the laptop alone:
```
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/backend/eval/run_windows.ps1 | iex"
```

**C: is full?** This one keeps everything on D: (`D:\hpe-fault-test`), including temporary files and the results.
For another drive, change the letter:
```
powershell -ExecutionPolicy Bypass -c "Set-Item env:FAULT_TEST_DRIVE D; irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/backend/eval/run_windows.ps1 | iex"
```
Windows itself still needs a few free GB on C: when memory fills up. If that is missing, the check in step 2 says so.

What happens by itself:
1. Checks that the drive has 5 GB free. Finds Python (if missing, downloads a private copy of Python 3.12; nothing is installed on the laptop) and installs packages in its own folder only (`%USERPROFILE%\hpe-fault-test`, or the one on the chosen drive).
2. Sends one tiny file to Supabase to see whether uploading works, then tries the heaviest load for 20 seconds. If either fails, the test is not started and the reason is shown.
3. Runs 13 steps with the team's generators (network: a real download from Cloudflare's public speed-test server,
   because Windows does not count traffic that stays inside the laptop), each 2 min quiet, 2 min load, 1 min recovery, with a checkpoint and
   time left after every step:
   round 1 at medium: cpu, memory, disk, network, bursty, stress, plus a "normal" everyday-use control;
   round 2 at high: the same six faults in reverse order. Readings are saved every second.
4. Uploads round 1 as soon as it ends, and everything at the end (unique names, retried up to 6 times).
5. Trains the team models on the laptop, scores the run, uploads the results page and opens it.
6. Ends with FINISHED SUCCESSFULLY, FINISHED WITH PROBLEMS plus the reason for each problem, or TEST FINISHED, BUT NOT
   SCORED when the readings are complete and only the scoring failed.

If a step fails, or part of its load stops early, it is tried once more after 30 s; if it fails again, the reason is recorded, the step is skipped and
the test goes on. If the test stops early, whatever was collected is kept (file ends in `_partial`) and uploaded.
A log is kept in `run_log.txt` in the same folder.
