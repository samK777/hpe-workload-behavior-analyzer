"""How well does each of the team's detectors work as an alarm on labelled data?
  laptops : the Windows fault tests in data/fault_test/
  v3_test : the dataset's test split; a fault is any run that is not "normal"
A detector counts as alarming when it flags 6 of the last 10 readings, the same rule the agent uses. "extra" is what would change
if it were allowed to raise an alarm next to the Windows model (laptops, each scored by a model trained on the others).

run:  .venv/bin/python eval/team_detectors.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config                                                        # noqa: E402
from app.core import preprocess                                               # noqa: E402
from app.services import diagnosis, features, team_detectors, windows_model   # noqa: E402


def held(flag):
    return pd.Series(np.asarray(flag, int)).rolling(diagnosis.ALARM_N, min_periods=1).sum().to_numpy() >= diagnosis.ALARM_K


def main():
    meta, models = features.meta(), diagnosis.load()
    rows, agent = [], []
    runs = windows_model.laptops()
    ready = {k: windows_model.prepare(d) for k, d in runs.items()}
    for name, raw in runs.items():
        raw = raw.reindex(columns=list(dict.fromkeys([*raw.columns, *preprocess.NUMERIC_FEATURE_COLS])))
        X, (_, y, use) = features.build(raw), ready[name]
        models["windows"] = windows_model.fit([r for k, r in ready.items() if k != name])
        ours = diagnosis.stages(raw, X, "WIN", windows_model.usual_level(raw))[0].alarm.to_numpy()[use]
        fault = (y != "normal")[use]
        agent.append({"caught": ours[fault].mean(), "quiet_flagged": ours[~fault].mean()})
        for k, (_, _, f) in team_detectors.flags(models["team"], X, meta["sentinel"]).items():
            a = held(f)[use]
            rows.append({"detector": k, "data": "laptops", "caught": a[fault].mean(), "quiet_flagged": a[~fault].mean(),
                         "extra_caught": (a | ours)[fault].mean() - ours[fault].mean(),
                         "extra_quiet_flagged": (a | ours)[~fault].mean() - ours[~fault].mean()})
    df = pd.read_csv(config.V3_CSV, low_memory=False)
    df = df[df.split == "test"].reset_index(drop=True)
    X, fault = df[meta["features_live"]].fillna(meta["sentinel"]), (df.workload_type != "normal").to_numpy()
    for k, (_, _, f) in team_detectors.flags(models["team"], X, meta["sentinel"]).items():
        a = np.concatenate([held(np.asarray(f)[g.index]) for _, g in df.groupby("run_id", sort=False)])
        order = np.concatenate([g.index for _, g in df.groupby("run_id", sort=False)])
        rows.append({"detector": k, "data": "v3_test", "caught": a[fault[order]].mean(), "quiet_flagged": a[~fault[order]].mean()})
    print(pd.DataFrame(agent).mean().rename("agent on new laptops").round(3).to_string())
    print(pd.DataFrame(rows).groupby(["data", "detector"]).mean().round(3).to_string())


if __name__ == "__main__":
    main()
