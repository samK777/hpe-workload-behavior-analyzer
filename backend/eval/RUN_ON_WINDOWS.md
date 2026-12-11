# Labelled fault test on a Windows laptop (one command, about 35 minutes)

Measures how well the anomaly detectors and the classifier really do, using known faults.
It only records readings: no dataset or model is changed, and no system setting is changed.

1. Close heavy apps and keep the laptop plugged in.
2. Open PowerShell and paste:
   ```
   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/ujjwal/backend/backend/eval/run_windows.ps1 | iex"
   ```
3. Leave it alone. It downloads the test, installs Python if missing (for this user only), installs
   psutil/numpy/pandas in its own folder, then runs six faults from the team's generators
   (cpu, memory, disk, network, bursty, stress: 2 min quiet, 2 min fault, 1 min recovery each).
4. When it says "Done", the result `run_win_<date>_<time>.csv` is on the Desktop. Send it back.
