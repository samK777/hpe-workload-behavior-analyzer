# Fault-injection demo (prototype)

Creates a real fault, then checks that it is noticed and recorded.

- `faults.py` starts a fault as its own process (`cpu_hog`, `memory_leak`, `disk_fill`), with a hard time limit and its own clean-up.
- `incident.py` records a quiet baseline, watches 8 system readings in a 3 s window and raises an incident when the largest z-score stays at 8 or above for 3 samples in a row.
- `incidents/` holds the three demo incidents from 19 October 2026. The host name and unrelated processes are removed.

| Fault | Noticed after | First guess |
|---|---|---|
| cpu_hog | 7.8 s | cpu_saturation (right) |
| memory_leak | 26.7 s | heavy_disk_io (wrong) |
| disk_fill | 30.8 s | network_flood (wrong) |

The guess is a simple rule on the top reading. The backend's diagnosis replaces it.

```bash
python src/incident_detection/incident.py --fault cpu_hog
```
