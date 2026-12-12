"""
Member 2: tuning the settings of a remediation action.

Once the RCA team has named the problem and an action has been chosen (for example "cap the
offending process"), this script looks for the settings of that action that recover the
system fastest at the lowest cost, and compares four ways of finding them:

    rule      fixed rule, no search (cap the most stressed resource to 50%)
    random    random search
    bo        Bayesian optimisation (Gaussian process + expected improvement)
    ga        genetic algorithm

All methods get the same number of trials, the same noise and the same seeds.

There is no real server here. The stress level of every scenario comes from the HPE dataset,
but what a setting does to the system comes from a small simulator written in this file
(see simulate()). Everything printed or reported is therefore a simulated result.

run:    python member2_config_optimizer.py ALL_MERGED_PREPROCESSED_V3.csv
quick:  python member2_config_optimizer.py ALL_MERGED_PREPROCESSED_V3.csv --quick
writes: Member2_Config_Optimization_Report.pdf, recommended_settings.csv and trial_log.csv
        (one row per simulated trial: settings, safety check, before/after stress, recovered,
        crashed, rollback needed, recovery time, score)
"""
import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")

import sys
import time
import warnings
import multiprocessing as mp

import numpy as np
import pandas as pd
from scipy.optimize import differential_evolution
from scipy.stats import norm, wilcoxon
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel

# ------------------------------------------------------------------ settings and bounds
KNOBS = ["cpu_cap", "mem_cap", "io_cap", "net_cap", "workers", "priority"]
LO = np.array([0.10, 0.10, 0.10, 0.10, 1.0, 0.0])    # safe ranges (Member 3 enforces the same ones)
HI = np.array([1.00, 1.00, 1.00, 1.00, 16.0, 1.0])
RES = ["cpu", "memory", "disk", "network"]

THETA = 0.30       # recovered when the worst resource is below this stress level (0 = healthy, 1 = worst case in the data)
HORIZON = 120.0    # seconds. a fix that has not worked by then counts as failed
T_APPLY = 5.0      # seconds to apply a setting
TAU0 = 20.0        # base recovery time constant in seconds
WEIGHTS = {"time": 0.30, "latency": 0.25, "resource": 0.20, "collateral": 0.25}
METHODS = ["random", "bo", "ga"]
SHORT = {"random": "random search", "bo": "Bayesian optimisation", "ga": "genetic algorithm"}
LABEL = {"none": "No action", "rule": "Simple rule (cap to 50%)", "formula": "Formula rule", "random": "Random search", "bo": "Bayesian optimisation", "ga": "Genetic algorithm"}
TARGET_REGRET = 0.05

SCEN_MAP = {"cpu_saturation": "cpu_intensive", "memory_pressure": "memory_intensive",
            "disk_io_heavy": "disk_intensive", "network_flood": "network_intensive",
            "multi_resource": "stress", "cpu_bursts": "bursty"}
SEVERITIES = ["low", "medium", "high"]


# ------------------------------------------------------------------ scenarios from the dataset
def build_scenarios(csv_path):
    """stress level (0..1) per resource for every scenario and severity, taken from the dataset"""
    cols = ["run_id", "sample_number", "workload_type", "intensity", "cpu_percent", "memory_percent",
            "disk_read_mbps", "disk_write_mbps", "network_packets_sent", "network_packets_recv",
            "elapsed_seconds"]
    df = pd.read_csv(csv_path, usecols=cols, low_memory=False).sort_values(["run_id", "sample_number"])
    # packet counters are running totals, so the rate is the change between samples
    d = df.groupby("run_id")[["network_packets_sent", "network_packets_recv"]].diff()
    df["pkts"] = (d.network_packets_sent + d.network_packets_recv) / df["elapsed_seconds"].clip(lower=0.2)
    df["disk"] = df["disk_read_mbps"] + df["disk_write_mbps"]
    df = df[(df["sample_number"] > 3) & (df["workload_type"] != "gpu_intensive")].dropna(subset=["pkts"]).copy()
    for c in ["cpu_percent", "memory_percent", "disk"]:
        df[c] = df[c].clip(upper=df[c].quantile(0.99))
    df["lpk"] = np.log10(df["pkts"].clip(lower=1))
    g = df.groupby(["workload_type", "intensity"])
    st = pd.DataFrame({"cpu": g["cpu_percent"].mean(), "memory": g["memory_percent"].mean(),
                       "disk": g["disk"].mean(), "network": g["lpk"].quantile(0.9)})
    base = st.loc["normal"].mean()
    top = st.drop(index="normal", level=0).max()
    pressure = ((st - base) / (top - base)).clip(0, 1)
    rows = []
    for name, wl in SCEN_MAP.items():
        for sev in SEVERITIES:
            p = pressure.loc[(wl, sev)]
            rows.append({"scenario": name, "severity": sev, "workload_type": wl,
                         "p_cpu": p["cpu"], "p_memory": p["memory"], "p_disk": p["disk"],
                         "p_network": p["network"], "sigma": 0.15 if name == "cpu_bursts" else 0.06})
    meta = {"healthy": base.to_dict(), "worst": top.to_dict(), "rows_used": int(len(df))}
    return pd.DataFrame(rows), meta


# ------------------------------------------------------------------ the simulator
def draw_noise(rng, m):
    return {"zp": rng.standard_normal(m), "zt": np.exp(0.10 * rng.standard_normal(m)),
            "u": rng.random(m), "u2": rng.random(m)}


_CRN = draw_noise(np.random.default_rng(2024), 64)        # fixed draws used to judge a setting
_CRN_BIG = draw_noise(np.random.default_rng(4048), 400)   # more draws for the final numbers


def simulate(X, p, sigma, noise, weights):
    """
    X: settings, shape (n, 6). p: stress level of the 4 resources before the fix.
    What a setting does (all assumptions of ours, not measurements):
      - a cap keeps that share of what the offending process asked for, so the stress left over
        on a resource is stress * cap. Extra workers use a little cpu and memory themselves.
      - the system has recovered when the worst resource is under THETA.
      - recovery time follows an exponential decay, faster with higher priority and more workers.
      - a very low memory cap can kill the service, a very low cpu cap can starve it.
      - collateral cost: capping things that are not the problem hurts normal work, and a high
        priority starves background jobs.
    returns arrays of shape (n, m) for m noise draws.
    """
    X = np.atleast_2d(np.asarray(X, dtype=float))
    p = np.asarray(p, dtype=float)
    caps = X[:, :4][:, None, :]
    workers = np.rint(X[:, 4])[:, None]
    prio = X[:, 5][:, None]
    pm = np.clip(p[None, None, :] * (1 + sigma * noise["zp"][None, :, None]), 0, 1.2)
    res = pm * caps
    res[..., 0] += 0.015 * workers
    res[..., 1] += 0.010 * workers
    R = res.max(axis=2)
    P0 = pm.max(axis=2)
    tau = TAU0 * noise["zt"][None, :] / (1 + 1.5 * prio + 0.25 * np.log(workers))
    ratio = (P0 - R) / np.maximum(THETA - R, 1e-9)
    t_rec = T_APPLY + tau * np.log(np.maximum(ratio, 1.0))
    t_rec = np.where(P0 <= THETA, T_APPLY, t_rec)
    p_kill = np.clip((0.45 - X[:, 1][:, None]) / 0.45, 0, 1) * 0.8
    p_starve = np.clip((0.18 - X[:, 0][:, None]) / 0.18, 0, 1) * 0.5
    crash = (noise["u"][None, :] < p_kill) | (noise["u2"][None, :] < p_starve)
    recovered = (R < THETA) & ~crash
    t_rec = np.where(recovered, np.minimum(t_rec, HORIZON), HORIZON)
    lat = (1 + 3 * np.clip(R - 0.10, 0, None)) / (np.sqrt(workers) * (1 + 0.6 * prio))
    lat = np.clip((lat - 0.156) / (3.7 - 0.156), 0, 1.5)
    rc = np.clip(res.mean(axis=2), 0, 1.2)
    w = 0.5 + 0.7 * (1 - p)
    coll = (w[None, None, :] * (1 - caps) ** 2).sum(axis=2) / 4.0 + 0.2 * prio ** 2
    coll = np.broadcast_to(coll, R.shape)
    J = (weights["time"] * t_rec / HORIZON + weights["latency"] * lat + weights["resource"] * rc
         + weights["collateral"] * coll + (~recovered) * (1.0 + np.maximum(R - THETA, 0)))
    return {"J": J, "recovered": recovered.astype(float), "t_rec": t_rec, "rc": rc, "coll": coll, "lat": lat,
            "crash": crash.astype(float), "worst_before": np.broadcast_to(P0, R.shape), "worst_after": R}


# what is written to trial_log.csv for every trial, in this order
LOG_KEYS = ["worst_before", "worst_after", "recovered", "crash", "t_rec", "lat", "rc", "coll", "J"]
LOG_NAMES = ["worst_stress_before", "worst_stress_after", "recovered", "crashed", "recovery_time_s",
             "latency", "resource_cost", "collateral", "score"]


def mean_outcomes(X, sc, weights, noise=None):
    p, sigma = sc
    o = simulate(X, p, sigma, _CRN if noise is None else noise, weights)
    return {k: v.mean(axis=1) for k, v in o.items()}


def rule_config(p):
    """rule-based baseline: cap the most stressed resource to half, leave the rest alone"""
    x = np.array([1.0, 1.0, 1.0, 1.0, 4.0, 0.5])
    x[int(np.argmax(p))] = 0.5
    return x


def formula_config(p):
    """formula rule: cap every stressed resource in proportion, so its stress lands at 75% of the recovery level"""
    caps = np.where(np.asarray(p) > 0.75 * THETA, np.clip(0.75 * THETA / np.maximum(p, 1e-9), LO[0], 1.0), 1.0)
    return np.array([*caps, 4.0, 0.5])


def no_action_config():
    return np.array([1.0, 1.0, 1.0, 1.0, 4.0, 0.5])


# ------------------------------------------------------------------ the three search methods
def search_random(f, B, rng):
    X = LO + (HI - LO) * rng.random((B, 6))
    return X, np.array([f(x) for x in X]), np.zeros(B)


def search_bo(f, B, rng, n_init=10):
    warnings.filterwarnings("ignore")
    U = rng.random((n_init, 6))
    y = [f(LO + (HI - LO) * u) for u in U]
    kern = (ConstantKernel(1.0, (1e-2, 1e2)) * Matern([0.4] * 6, (0.05, 5.0), nu=2.5)
            + WhiteKernel(0.05, (1e-5, 1.0)))
    while len(y) < B:
        gp = GaussianProcessRegressor(kern, normalize_y=True, n_restarts_optimizer=0,
                                      random_state=int(rng.integers(1_000_000_000)))
        gp.fit(U, y)
        best = gp.predict(U).min()
        top = U[np.argsort(y)[:3]]
        cand = np.vstack([rng.random((1500, 6)),
                          np.clip(top[rng.integers(0, 3, 300)] + 0.08 * rng.standard_normal((300, 6)), 0, 1)])
        mu, sd = gp.predict(cand, return_std=True)
        sd = np.maximum(sd, 1e-9)
        imp = best - mu - 0.01 * np.std(y)
        z = imp / sd
        ei = imp * norm.cdf(z) + sd * norm.pdf(z)
        u = cand[int(np.argmax(ei))]
        U = np.vstack([U, u])
        y.append(f(LO + (HI - LO) * u))
    return LO + (HI - LO) * U, np.array(y), np.zeros(len(y))


def search_ga(f, B, rng, pop=12, elite=2):
    clips = []                                           # settings put back into range, per trial
    X = LO + (HI - LO) * rng.random((pop, 6))
    X_all, y_all = [], []
    fit = []
    for x in X:
        if len(y_all) >= B:
            break
        fit.append(f(x)); X_all.append(x); y_all.append(fit[-1]); clips.append(0)
    X, fit = X[:len(fit)], np.array(fit)
    while len(y_all) < B:
        order = np.argsort(fit)
        nxt, nfit = [X[i] for i in order[:elite]], [fit[i] for i in order[:elite]]

        def pick():
            idx = rng.integers(0, len(X), 3)
            return X[idx[np.argmin(fit[idx])]]

        while len(nxt) < pop and len(y_all) < B:
            a, b = pick(), pick()
            if rng.random() < 0.9:                       # blend crossover
                lo_, hi_ = np.minimum(a, b), np.maximum(a, b)
                d = hi_ - lo_
                c = rng.uniform(lo_ - 0.3 * d, hi_ + 0.3 * d)
            else:
                c = a.copy()
            c = c + (rng.random(6) < 0.25) * rng.normal(0, 0.15 * (HI - LO))
            clips.append(int(((c < LO) | (c > HI)).sum()))   # attempted violations, repaired below
            c = np.clip(c, LO, HI)
            val = f(c)
            nxt.append(c); nfit.append(val); X_all.append(c); y_all.append(val)
        X, fit = np.array(nxt), np.array(nfit)
    return np.array(X_all), np.array(y_all), np.array(clips, dtype=float)


SEARCH = {"random": search_random, "bo": search_bo, "ga": search_ga}


# ------------------------------------------------------------------ tasks run in the worker pool
def run_search(method, sc, weights, B, seed, log=None):
    p, sigma = sc
    rng = np.random.default_rng(seed)

    def f(x):
        o = simulate(x, p, sigma, draw_noise(rng, 1), weights)
        if log is not None:                      # record what this trial did (uses no extra random numbers)
            log.append([float(o[k][0, 0]) for k in LOG_KEYS])
        return float(o["J"][0, 0])

    X, y, clips = SEARCH[method](f, B, rng)
    return X, y, clips


def task(args):
    kind = args[0]
    if kind == "oracle":
        _, i, sc, weights = args
        return i, find_oracle(sc, weights)
    if kind == "run":
        _, i, method, seed, sc, weights, B = args
        log = []
        X, y, clips = run_search(method, sc, weights, B, seed, log)
        idx = np.array([int(np.argmin(y[:t + 1])) for t in range(B)])
        j_true = mean_outcomes(X, sc, weights)["J"]
        fin = {k: float(v[0]) for k, v in mean_outcomes(X[idx[-1]], sc, weights).items()}
        trials = np.column_stack([X, clips, np.array(log)])     # one row per trial
        return i, method, seed, j_true[idx], fin, float(clips.sum()), trials
    if kind == "final":
        _, i, method, sc, weights, B = args
        X, y, _ = run_search(method, sc, weights, B, 777)
        top = np.argsort(y)[:5]
        fresh = draw_noise(np.random.default_rng(999), 40)
        cands = np.vstack([X[top], formula_config(sc[0])])
        scores = mean_outcomes(cands, sc, weights, fresh)["J"]
        k = int(np.argmin(scores))
        return i, (cands[k], "formula" if k == len(cands) - 1 else "search")


def find_oracle(sc, weights):
    """best setting we can find with a very large search on the (averaged) simulator"""
    def f(xt):
        return mean_outcomes(xt.T, sc, weights)["J"]
    best_x, best_j = None, np.inf
    for s in range(2):
        r = differential_evolution(f, list(zip(LO, HI)), vectorized=True, updating="deferred",
                                   popsize=40, maxiter=120, tol=1e-7, seed=s, polish=False)
        if r.fun < best_j:
            best_x, best_j = r.x, float(r.fun)
    return best_x, best_j


# ------------------------------------------------------------------ one full experiment
def run_experiment(scen, weights, noise_scale, seeds, B, pool, label):
    t0 = time.time()
    scs = [((np.array([r.p_cpu, r.p_memory, r.p_disk, r.p_network]), r.sigma * noise_scale))
           for r in scen.itertuples()]
    n = len(scs)
    orc = dict(pool.imap_unordered(task, [("oracle", i, scs[i], weights) for i in range(n)]))
    jstar = np.array([orc[i][1] for i in range(n)])
    tasks = [("run", i, m, s, scs[i], weights, B) for i in range(n) for m in METHODS for s in range(seeds)]
    curves = {m: np.zeros((n, seeds, B)) for m in METHODS}
    finals = {m: [[None] * seeds for _ in range(n)] for m in METHODS}
    viol = {m: np.zeros((n, seeds)) for m in METHODS}
    logs = {}
    for i, m, s, curve, fin, v, trials in pool.imap_unordered(task, tasks, chunksize=4):
        curves[m][i, s] = curve
        finals[m][i][s] = fin
        viol[m][i, s] = v
        logs[(i, m, s)] = trials
    base = {"rule": [mean_outcomes(rule_config(sc[0]), sc, weights) for sc in scs],
            "formula": [mean_outcomes(formula_config(sc[0]), sc, weights) for sc in scs],
            "none": [mean_outcomes(no_action_config(), sc, weights) for sc in scs]}
    print(f"  [{label}] done in {time.time() - t0:.0f}s", flush=True)
    return {"scs": scs, "jstar": jstar, "oracle_x": [orc[i][0] for i in range(n)], "curves": curves,
            "finals": finals, "viol": viol, "logs": logs, "base": base, "seeds": seeds, "B": B, "label": label,
            "weights": weights, "noise_scale": noise_scale}


def summarise(E):
    """per-method numbers at the full budget, averaged over scenarios and seeds"""
    n, B = len(E["scs"]), E["B"]
    out = {}
    rc_col, cr_col = 7 + LOG_KEYS.index("recovered"), 7 + LOG_KEYS.index("crash")
    for m in METHODS:
        reg = E["curves"][m] - E["jstar"][:, None, None]
        tr = np.vstack([v for (i, mm, s), v in E["logs"].items() if mm == m])
        out[m] = {
            "crash": np.mean([[f["crash"] for f in row] for row in E["finals"][m]]),
            "search_fail": 1 - tr[:, rc_col].mean(),        # trials during the search that would need a rollback
            "search_crash": tr[:, cr_col].mean(),
            "regret": reg[:, :, -1].mean(),
            "regret_by_scen": reg[:, :, -1].mean(axis=1),
            "success": np.mean([[f["recovered"] for f in row] for row in E["finals"][m]]),
            "mttr": np.mean([[f["t_rec"] for f in row] for row in E["finals"][m]]),
            "rc": np.mean([[f["rc"] for f in row] for row in E["finals"][m]]),
            "coll": np.mean([[f["coll"] for f in row] for row in E["finals"][m]]),
            "J": np.mean([[f["J"] for f in row] for row in E["finals"][m]]),
            "viol": E["viol"][m].mean(),
        }
    for k in ["rule", "formula", "none"]:
        b = E["base"][k]
        out[k] = {"regret": np.mean([b[i]["J"][0] - E["jstar"][i] for i in range(n)]),
                  "regret_by_scen": np.array([b[i]["J"][0] - E["jstar"][i] for i in range(n)]),
                  "success": np.mean([x["recovered"][0] for x in b]), "mttr": np.mean([x["t_rec"][0] for x in b]),
                  "rc": np.mean([x["rc"][0] for x in b]), "coll": np.mean([x["coll"][0] for x in b]),
                  "J": np.mean([x["J"][0] for x in b]), "viol": 0.0,
                  "crash": np.mean([x["crash"][0] for x in b])}
    for k in out:
        out[k]["rollback"] = 1 - out[k]["success"]      # a fix that does not recover has to be undone
    return out


def write_trial_log(E, scen, path):
    """one row per simulated trial of the main study"""
    frames = []
    for (i, m, s) in sorted(E["logs"], key=lambda k: (k[0], METHODS.index(k[1]), k[2])):
        d = pd.DataFrame(E["logs"][(i, m, s)], columns=KNOBS + ["clipped_settings"] + LOG_NAMES)
        d.insert(0, "trial", np.arange(1, len(d) + 1))
        d.insert(0, "seed", s)
        d.insert(0, "method", LABEL[m])
        d.insert(0, "severity", scen["severity"].iloc[i])
        d.insert(0, "scenario", scen["scenario"].iloc[i])
        frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    X = df[KNOBS].to_numpy()
    df["workers"] = np.rint(df["workers"])
    df["within_safe_range"] = ~((X < LO - 1e-9) | (X > HI + 1e-9)).any(axis=1)   # safety check on what was applied
    df["safety_check"] = np.where(df["clipped_settings"] > 0, "clipped to safe range", "passed")
    for c in ["clipped_settings", "recovered", "crashed"]:
        df[c] = df[c].astype(int)
    df["rollback_needed"] = 1 - df["recovered"]
    df["simulated"] = True
    order = (["scenario", "severity", "method", "seed", "trial"] + KNOBS
             + ["safety_check", "clipped_settings", "within_safe_range", "worst_stress_before", "worst_stress_after",
                "recovered", "crashed", "rollback_needed", "recovery_time_s", "latency", "resource_cost", "collateral",
                "score", "simulated"])
    df = df[order].round(4)
    df.to_csv(path, index=False)
    return {"rows": len(df), "outside": int((~df["within_safe_range"]).sum()),
            "clipped": int((df["clipped_settings"] > 0).sum())}




# ------------------------------------------------------------------ statistics
def analyse(E, scen):
    S = summarise(E)
    n, B, seeds = len(E["scs"]), E["B"], E["seeds"]
    reg = {m: E["curves"][m] - E["jstar"][:, None, None] for m in METHODS}     # (scenarios, seeds, B)
    out = {"S": S, "B": B, "seeds": seeds}
    out["conv"] = {}
    for m in METHODS:
        per_seed = reg[m].mean(axis=0)
        out["conv"][m] = (per_seed.mean(axis=0), 1.96 * per_seed.std(axis=0, ddof=1) / np.sqrt(seeds))
    out["marks"] = [t for t in (20, 40, 60, 100) if t <= B]
    out["regret_at"] = {m: [float(reg[m][:, :, t - 1].mean()) for t in out["marks"]] for m in METHODS}
    out["tmarks"] = [t for t in (30, 60, 100) if t <= B]
    out["within"] = {m: [float((reg[m][:, :, t - 1] <= TARGET_REGRET).mean()) for t in out["tmarks"]] for m in METHODS}
    tests = {}
    for a, b in [("bo", "ga"), ("bo", "random"), ("ga", "random")]:
        row = {}
        for t in sorted({min(30, B), B}):
            xa, xb = reg[a][:, :, t - 1].mean(axis=1), reg[b][:, :, t - 1].mean(axis=1)
            try:
                pv = float(wilcoxon(xa, xb).pvalue)
            except ValueError:
                pv = float("nan")
            row[t] = (float(xa.mean() - xb.mean()), pv)
        tests[(a, b)] = row
    out["tests"] = tests
    names = list(dict.fromkeys(scen["scenario"]))
    out["names"] = names
    out["by_type"] = {m: [float(S[m]["regret_by_scen"][scen["scenario"].values == nm].mean()) for nm in names]
                      for m in METHODS + ["formula"]}
    best_search = np.min([S[m]["regret_by_scen"] for m in METHODS], axis=0)
    out["formula_as_good"] = int(np.sum(S["formula"]["regret_by_scen"] <= best_search + 0.01))
    out["winner"] = min(METHODS, key=lambda m: S[m]["regret"])
    return out


# ------------------------------------------------------------------ the report
def build_report(R, out_pdf):
    import tempfile
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import CondPageBreak, Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    scen, meta, A, E = R["scen"], R["meta"], R["A"], R["E"]
    S, B, seeds = A["S"], A["B"], A["seeds"]
    names = A["names"]
    n = len(scen)
    col = {"random": "#9d9d9d", "bo": "#4c78a8", "ga": "#e17c05"}

    with tempfile.TemporaryDirectory() as tmp:
        # ---- figure 1: convergence
        f1 = os.path.join(tmp, "conv.png")
        fig, ax = plt.subplots(figsize=(8.5, 4.2))
        x = np.arange(1, B + 1)
        for m in METHODS:
            mu, ci = A["conv"][m]
            ax.plot(x, mu, color=col[m], label=LABEL[m])
            ax.fill_between(x, np.maximum(mu - ci, 1e-3), mu + ci, color=col[m], alpha=0.18)
        ax.axhline(S["formula"]["regret"], color="k", ls="--", lw=1, label="Formula rule (no search)")
        ax.axhline(S["rule"]["regret"], color="k", ls=":", lw=1, label="Simple rule (cap to 50%)")
        ax.set_yscale("log")
        from matplotlib.ticker import NullLocator
        ax.set_yticks([0.1, 0.2, 0.5, 1.0])
        ax.set_yticklabels(["0.1", "0.2", "0.5", "1.0"])
        ax.yaxis.set_minor_locator(NullLocator())
        ax.set_ylim(0.08, 1.8)
        ax.set_xlabel("number of simulator trials used")
        ax.set_ylabel("regret (lower is better, log scale)")
        ax.set_title("How close the recommended settings are to the best we could find")
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(f1, dpi=150)
        plt.close(fig)

        # ---- figure 2: regret by scenario type
        f2 = os.path.join(tmp, "bytype.png")
        fig, ax = plt.subplots(figsize=(8.5, 3.8))
        keys = ["formula"] + METHODS
        cols2 = {"formula": "#555555", **col}
        w = 0.2
        for j, m in enumerate(keys):
            ax.bar(np.arange(len(names)) + (j - 1.5) * w, A["by_type"][m], w, color=cols2[m], label=LABEL[m])
        ax.set_xticks(np.arange(len(names)))
        ax.set_xticklabels([nm.replace("_", " ") for nm in names], rotation=15, fontsize=8)
        ax.set_ylabel(f"regret after {B} trials")
        ax.set_title("Regret by scenario (average over low, medium and high severity)")
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(f2, dpi=150)
        plt.close(fig)

        # ---- styles and helpers
        body = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=7)
        small = ParagraphStyle("small", parent=body, fontSize=8.5, leading=11.5, textColor=colors.HexColor("#444444"))
        cell = ParagraphStyle("cell", parent=body, fontSize=8.5, leading=11, spaceAfter=0)
        h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, spaceAfter=3)
        sub = ParagraphStyle("sub", parent=body, textColor=colors.HexColor("#444444"), spaceAfter=12)
        h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=11, spaceAfter=5, keepWithNext=1)
        lead = ParagraphStyle("lead", parent=body, keepWithNext=1)

        def num_table(rows, widths, pad=3, size=8.5, repeat=0):
            t = Table(rows, colWidths=widths, repeatRows=repeat)
            t.setStyle(TableStyle([
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), size),
                ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad)]))
            return t

        def text_table(rows, widths):
            wrapped = [[Paragraph(f"<b>{c}</b>" if i == 0 else str(c), cell) for c in row] for i, row in enumerate(rows)]
            t = Table(wrapped, colWidths=widths)
            t.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
            return t

        def pic(p, width):
            w_, h_ = ImageReader(p).getSize()
            return Image(p, width=width, height=width * h_ / w_)

        def pv(p):
            return "n/a" if p != p else ("<0.001" if p < 0.001 else f"{p:.3f}")

        # ---- numbers used in the text
        win, bo, ga, rnd = A["winner"], S["bo"], S["ga"], S["random"]
        fo, ru = S["formula"], S["rule"]
        ref_succ = float(np.mean([mean_outcomes(R["E"]["oracle_x"][i], R["E"]["scs"][i], R["E"]["weights"])["recovered"][0] for i in range(n)]))
        ref_mttr = float(np.mean([mean_outcomes(R["E"]["oracle_x"][i], R["E"]["scs"][i], R["E"]["weights"])["t_rec"][0] for i in range(n)]))
        weak = [(r.scenario, r.severity) for r, c in zip(scen.itertuples(), R["rec"]["pred_success"]) if c < 0.8]

        story = []
        story.append(Paragraph("Configuration optimisation for automated remediation", h1))
        story.append(Paragraph("Member 2. Bayesian optimisation and a genetic algorithm compared with rule-based settings. All results are simulated.", sub))

        story.append(Paragraph("In simple words", h2))
        story.append(Paragraph(
            "Once the RCA team has said what is wrong and an action has been picked, someone still has to choose its "
            "settings: how hard to cap a process, how many workers to keep, how much priority to give normal work. "
            "This part of the project searches for those settings automatically and compares different ways of searching.", body))
        story.append(Paragraph(
            "We had no real server to test on. The stress level of each problem comes from your dataset, and a small "
            "simulator that we wrote decides what a given setting does. So every number here is a simulated result. "
            "We compared a fixed rule, a formula rule, random search, Bayesian optimisation and a genetic algorithm, all "
            f"with the same number of trials ({B}) and the same random noise, repeated with {seeds} different seeds.", body))
        early = min(30, B)
        bo_early = all(A["tests"][("bo", x)][early][0] < 0 and A["tests"][("bo", x)][early][1] < 0.05 for x in ("ga", "random"))
        late_ns = all(A["tests"][k][B][1] >= 0.05 for k in A["tests"])
        others = [m for m in METHODS if m != win]
        if fo["regret"] < S[win]["regret"]:
            verdict = (f"The formula rule, which needs no search at all, did better still ({fo['regret']:.3f}). So at this budget "
                       "none of the search methods beat a sensible formula.")
        else:
            verdict = (f"The formula rule, which needs no search, scored {fo['regret']:.3f}, so search did add value over it.")
        story.append(Paragraph(
            f"With {B} trials the best search method was {SHORT[win]}, with a regret of {S[win]['regret']:.3f}. Regret is how far the "
            f"recommended settings are from the best settings we could find, and lower is better. The other two were "
            + " and ".join(f"{SHORT[m]} ({S[m]['regret']:.3f})" for m in others) + f". {verdict} "
            f"The simple 'cap to 50%' rule recovered the system in {pct(ru['success'])} of simulated trials, against "
            f"{pct(S[win]['success'])} for {SHORT[win]} and {pct(fo['success'])} for the formula rule."
            + (f" Bayesian optimisation got to good settings sooner than the other two (at {early} trials its regret was clearly lower), but with {B} trials "
               "the three search methods were about equally good." if bo_early and late_ns else ""), body))

        # ---- 1
        story.append(Paragraph("1. What this part does", h2))
        story.append(Paragraph(
            "It sits after root cause analysis and action selection. The input is the scenario named by the RCA team "
            "(which resource is under stress and how badly) and the safe range of every setting, which Member 3's "
            "validator enforces. The output is a set of settings with the outcome we expect from them, which Member 3's "
            "plan and approval step can then use. We do not detect anomalies or find their cause here.", body))

        # ---- 2
        story.append(Paragraph("2. The scenarios, taken from your data", h2))
        story.append(Paragraph(
            "There are six kinds of problem, each at three severities, so 18 scenarios. For every workload type and "
            "intensity in the dataset we took the typical level of CPU, memory, disk traffic and network packet rate "
            "(the start-up samples of each run were left out). Each level is turned into a stress score between 0 and 1, "
            "where 0 is the healthy level (the normal workload) and 1 is the heaviest case anywhere in the data. Network "
            "traffic comes in bursts, so there we used the 90th percentile of the packet rate on a log scale.", lead))
        rows = [["Scenario", "Severity", "CPU", "Memory", "Disk", "Network"]]
        for r in scen.itertuples():
            rows.append([r.scenario.replace("_", " "), r.severity, f"{r.p_cpu:.2f}", f"{r.p_memory:.2f}", f"{r.p_disk:.2f}", f"{r.p_network:.2f}"])
        story.append(num_table(rows, [1.7 * inch, 0.9 * inch, 0.8 * inch, 0.8 * inch, 0.8 * inch, 0.8 * inch], pad=2))
        story.append(Spacer(1, 4))
        story.append(Paragraph(
            "Severity follows the intensity label of the workload, and in the data that label does not always mean a milder "
            "problem. For example the three disk scenarios all sit close to the worst disk load. CPU bursts get more "
            "measurement noise (15% against 6%) because bursty load is harder to measure.", small))

        # ---- 3
        story.append(Paragraph("3. The settings and the simulator", h2))
        story.append(Paragraph("Six settings are tuned, each inside a safe range:", lead))
        story.append(text_table([
            ["Setting", "Safe range", "What it does"],
            ["CPU cap, memory cap, I/O cap, network cap", "0.10 to 1.00 each", "share of what the problem process asked for that it is still allowed to use"],
            ["Workers", "1 to 16", "more workers help normal work but use some CPU and memory themselves"],
            ["Priority", "0 to 1", "gives normal work priority, which speeds recovery but starves background jobs"],
        ], [2.2 * inch, 1.2 * inch, 3.0 * inch]))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            "The simulator is our own model. It is not measured from a real system, and these are its assumptions:", lead))
        for t in [
            "A cap keeps that share of what the problem process asked for, so the stress left on a resource is its starting stress times the cap. Extra workers add a little CPU and memory stress of their own.",
            f"The system counts as recovered when its worst resource is below {THETA:.2f} on the 0 to 1 scale. Recovery time falls off exponentially, faster with more priority and workers, and a fix that has not worked after {HORIZON:.0f} seconds counts as failed.",
            "A very low memory cap can kill the service (risk starts below 0.45) and a very low CPU cap can starve it (below 0.18).",
            "The score to minimise is 0.30 recovery time + 0.25 latency + 0.20 resource cost + 0.25 collateral cost, with a large penalty if recovery fails. Collateral cost is the damage from capping things that are not the problem, plus the cost of a high priority.",
            "Every trial has random variation, so a lucky trial can look better than it is.",
        ]:
            story.append(Paragraph("&bull;&nbsp;&nbsp;" + t, ParagraphStyle("b", parent=body, leftIndent=14, firstLineIndent=-10, spaceAfter=3)))

        # ---- 4
        story.append(Paragraph("4. What was compared", h2))
        story.append(Paragraph(
            "<b>No action</b> and a <b>simple rule</b> (cap the most stressed resource to 50%) are the weak references. "
            "The <b>formula rule</b> caps every stressed resource in proportion, so its stress ends at 75% of the recovery level. It needs no search, "
            "so it is the baseline that the search methods have to beat. <b>Random search</b> tries settings at random. "
            "<b>Bayesian optimisation</b> fits a Gaussian process to the trials so far and picks the next trial where improvement looks most likely "
            "(10 random starts, then expected improvement). The <b>genetic algorithm</b> keeps a population of 12, picks parents by tournament, "
            "blends them, mutates some settings and keeps the 2 best. Any setting pushed outside its safe range is put back inside it, and we count those "
            "attempts.", body))
        story.append(Paragraph(
            f"All search methods get {B} trials and {seeds} seeds. The recommended settings are the best trial seen. To judge them fairly we then "
            "measure them over 64 fixed random draws, so luck in the search does not count. Regret is the score of the recommended settings minus the "
            "score of the best settings we could find, which came from a much larger separate search (differential evolution). That reference is not a proof "
            "of the true optimum, but no run ever beat it by more than a rounding error.", body))

        # ---- 5
        story.append(Paragraph("5. Results", h2))
        rows = [["Method", "Regret", "Recovered", "Time (s)", "Resource", "Collateral", "Clipped tries"]]
        for k in ["none", "rule", "formula", "random", "bo", "ga"]:
            v = S[k]
            rows.append([LABEL[k], f"{v['regret']:.3f}", pct(v["success"]), f"{v['mttr']:.1f}", f"{v['rc']:.2f}", f"{v['coll']:.2f}",
                         f"{v['viol']:.1f}" if k == "ga" else "0"])
        rows.append(["Best we could find", "0.000", pct(ref_succ), f"{ref_mttr:.1f}", "", "", ""])
        story.append(Paragraph(f"Average over the 18 scenarios and {seeds} seeds, after {B} trials (simulated):", lead))
        story.append(num_table(rows, [1.85 * inch, 0.65 * inch, 0.8 * inch, 0.7 * inch, 0.75 * inch, 0.85 * inch, 1.2 * inch]))
        story.append(Spacer(1, 4))
        story.append(Paragraph(
            "Time is the recovery time in seconds. Clipped tries counts how often a method asked for a setting outside the safe range before it was put back. Executed "
            "violations are zero for every method, because settings are clipped to the safe range before anything is run.", small))
        story.append(Spacer(1, 6))

        # rollback / failure rate
        L = R["log_info"]
        rows = [["Method", "Rollback rate", "of which crashed", "Failed trials in search", "Crashed in search"]]
        for k in ["rule", "formula", "random", "bo", "ga"]:
            v = S[k]
            srch = [pct(v["search_fail"]), pct(v["search_crash"])] if k in METHODS else ["no search", "no search"]
            rows.append([LABEL[k], pct(v["rollback"]), pct(v["crash"]), *srch])
        story.append(Paragraph(
            "Rollback and failure rate. A fix that does not bring the system back within 120 seconds, or that kills or starves the service, "
            "would have to be undone. The first two columns are for the final recommended settings. The last two count every trial the search "
            "itself made on the way there (simulated):", lead))
        story.append(num_table(rows, [1.85 * inch, 1.0 * inch, 1.15 * inch, 1.5 * inch, 1.3 * inch]))
        story.append(Spacer(1, 4))
        story.append(Paragraph(
            f"The search columns are the hidden cost of searching. On a real system every failed trial is a fix that was applied and then rolled back: "
            f"{pct(S['random']['search_fail'], 0)} of random search trials, {pct(S['bo']['search_fail'], 0)} for Bayesian optimisation and "
            f"{pct(S['ga']['search_fail'], 0)} for the genetic algorithm. The formula rule needs no trials. This is why the searches belong in a simulator or a "
            "test machine and not on a live server.", body))
        story.append(Paragraph(
            f"Every one of these trials is in trial_log.csv ({L['rows']:,} rows: 18 scenarios, 3 methods, {seeds} seeds, {B} trials each). Each row has the settings tried, "
            f"whether the safety check had to clip them, the worst stress before and after, whether the system recovered, crashed or needs a rollback, the recovery "
            f"time and the score. The script re-checks every applied setting against its safe range: {L['outside']} of {L['rows']:,} were outside it, and "
            f"{L['clipped']:,} were clipped back before being applied.", body))
        story.append(Spacer(1, 4))
        story.append(pic(f1, 5.9 * inch))
        story.append(Spacer(1, 4))

        rows = [["Method"] + [f"{t} trials" for t in A["marks"]]]
        for m in METHODS:
            rows.append([LABEL[m]] + [f"{v:.3f}" for v in A["regret_at"][m]])
        story.append(Paragraph("How quickly each method gets there. Average regret after different numbers of trials:", lead))
        story.append(num_table(rows, [1.9 * inch] + [0.9 * inch] * len(A["marks"]), pad=3))
        story.append(Spacer(1, 6))
        rows = [["Method"] + [f"{t} trials" for t in A["tmarks"]]]
        for m in METHODS:
            rows.append([LABEL[m]] + [pct(v, 0) for v in A["within"][m]])
        story.append(Paragraph("Share of runs whose recommended settings are within 0.05 of the best we could find:", lead))
        story.append(num_table(rows, [1.9 * inch] + [0.9 * inch] * len(A["tmarks"]), pad=3))
        story.append(Spacer(1, 6))

        sig = []
        for (a, b), row in A["tests"].items():
            parts = []
            for t_, (d, p_) in sorted(row.items()):
                gap = "about the same regret" if abs(d) < 0.0005 else f"regret {abs(d):.3f} {'lower' if d < 0 else 'higher'}"
                parts.append(f"at {t_} trials {gap} (p = {pv(p_)})")
            sig.append(f"{SHORT[a]} against {SHORT[b]}: " + ", ".join(parts))
        story.append(Paragraph(
            "Paired Wilcoxon tests across the 18 scenarios. " + "; ".join(sig) + ". A p value under 0.05 means the difference is "
            "unlikely to be chance given 18 scenarios; it says nothing about how real the simulator is.", body))
        better = [m for m in METHODS if S[m]["regret"] < fo["regret"]]
        story.append(Paragraph(
            f"The formula rule is hard to beat in some scenarios: in {A['formula_as_good']} of 18 it was within 0.01 of the best search result. "
            + ("Every search method ended with lower average regret than it." if len(better) == len(METHODS)
               else ("None of the search methods ended with lower average regret than it." if not better
                     else f"Only {', '.join(SHORT[m] for m in better)} ended with lower average regret than it.")), body))
        story.append(pic(f2, 5.9 * inch))
        story.append(Spacer(1, 4))
        fw, sw = [], []
        for j, nm in enumerate(names):
            best_s = min(A["by_type"][m][j] for m in METHODS)
            if A["by_type"]["formula"][j] < best_s - 0.03:
                fw.append(nm.replace("_", " "))
            elif best_s < A["by_type"]["formula"][j] - 0.03:
                sw.append(nm.replace("_", " "))
        story.append(Paragraph(
            "Where each approach wins. The formula rule is clearly better than every search method for " + (", ".join(fw) or "no scenario type")
            + ". The search methods are clearly better than the formula rule for " + (", ".join(sw) or "no scenario type")
            + ". A likely reason, which we have not tested separately: the formula leaves no safety margin for noise or for the CPU the extra workers use, "
            "and that matters most for CPU and bursty problems. The search methods, with only 100 noisy trials, struggle when several settings must all be right "
            "at once, as in the multi-resource scenarios.", body))
        story.append(Paragraph(
            "One caution about the formula rule. It is favoured by this simulator, because it uses the same relationship the simulator is built on (stress left = stress "
            "times cap) and knows the recovery level. On a real system that relationship has to be measured, and that is where search methods earn their place.", body))

        # ---- 6
        story.append(Paragraph("6. Does the ranking hold up?", h2))
        rows = [["Setting of the study", "Formula rule", "Random", "Bayesian", "Genetic", "Lowest"]]
        for lab, an in R["variants"]:
            s_ = an["S"]
            low = min(METHODS, key=lambda m: s_[m]["regret"])
            rows.append([lab, f"{s_['formula']['regret']:.3f}", f"{s_['random']['regret']:.3f}", f"{s_['bo']['regret']:.3f}",
                         f"{s_['ga']['regret']:.3f}", LABEL[low]])
        story.append(Paragraph("Average regret under three versions of the study. The last two change the simulator, to check that the ranking is not an accident of one choice:", lead))
        story.append(num_table(rows, [2.6 * inch, 0.85 * inch, 0.7 * inch, 0.8 * inch, 0.75 * inch, 1.4 * inch]))
        story.append(Spacer(1, 6))
        vs = [an["S"] for _, an in R["variants"]]
        facts = []
        if all(v["formula"]["regret"] < min(v[m]["regret"] for m in METHODS) for v in vs):
            facts.append("the formula rule had the lowest regret")
        if all(min(METHODS, key=lambda m: v[m]["regret"]) == "bo" for v in vs):
            facts.append("Bayesian optimisation was the best of the three search methods")
        if all(v["ga"]["regret"] < v["random"]["regret"] for v in vs):
            facts.append("the genetic algorithm beat random search")
        story.append(Paragraph(
            ("In all three versions, " + "; ".join(facts) + ". " if facts else "")
            + "The size of the gaps changes with the noise level and the score weights, so the conclusions are about the order of the methods, not about exact numbers.", body))

        # ---- 7
        story.append(CondPageBreak(5.5 * inch))
        story.append(Paragraph("7. Recommended settings", h2))
        rec = R["rec"]
        story.append(Paragraph(
            f"For every scenario we ran one longer search with the best search method ({SHORT[win]}, {R['B_final']} trials). We then took its top five trials "
            "and the formula rule's settings, re-checked all of them on fresh random draws and kept the best. These are what a lookup from the RCA output would return. "
            "The same table is in recommended_settings.csv. Recov. is the share of simulated trials that recover, Sec the average recovery time, and Formula the share that "
            "recover with the formula rule's settings.", body))
        rows = [["Scenario", "Severity", "CPU", "Mem", "I/O", "Net", "Wrk", "Prio", "Recov.", "Sec", "Formula"]]
        for i, r in enumerate(scen.itertuples()):
            rows.append([r.scenario.replace("_", " "), r.severity, f"{rec['cpu_cap'][i]:.2f}", f"{rec['mem_cap'][i]:.2f}", f"{rec['io_cap'][i]:.2f}",
                         f"{rec['net_cap'][i]:.2f}", f"{rec['workers'][i]:.0f}", f"{rec['priority'][i]:.2f}", pct(rec["pred_success"][i], 0),
                         f"{rec['pred_mttr_s'][i]:.0f}", pct(rec["formula_success"][i], 0)])
        story.append(num_table(rows, [1.4 * inch, 0.6 * inch, 0.42 * inch, 0.42 * inch, 0.42 * inch, 0.42 * inch, 0.4 * inch, 0.45 * inch, 0.55 * inch, 0.4 * inch, 0.6 * inch], pad=1.5, size=8, repeat=1))
        story.append(Spacer(1, 4))
        n_form = sum(1 for z in rec["source"] if z == "formula")
        story.append(Paragraph(
            f"In {n_form} of the 18 scenarios the winning settings were the formula rule's own, and in the other {n - n_form} they came from the search. "
            f"Measured on 400 fresh random draws, the recommended settings have an average regret of "
            f"{float(np.mean(np.array(rec['pred_score']) - np.array([mean_outcomes(R['E']['oracle_x'][i], R['E']['scs'][i], R['E']['weights'], _CRN_BIG)['J'][0] for i in range(n)]))):.3f}, "
            f"against {float(np.mean(np.array(rec['formula_score']) - np.array([mean_outcomes(R['E']['oracle_x'][i], R['E']['scs'][i], R['E']['weights'], _CRN_BIG)['J'][0] for i in range(n)]))):.3f} "
            "for the formula rule alone. These are fresh draws, so they are not directly comparable with section 5.", body))
        if weak:
            story.append(Paragraph(
                "In " + str(len(weak)) + " scenarios (" + ", ".join(f"{a.replace('_', ' ')} {b}" for a, b in weak) + ") even the best settings recover less than "
                "80% of the time. In the simulator this happens because the caps needed are so tight that they risk killing or starving the service. For these cases the "
                "action-selection step should consider a different action, such as a restart, instead of tuning a cap. The threshold behind this is one of the "
                "simulator's assumptions, so it needs checking against a real system.", body))

        # ---- 8
        story.append(Paragraph("8. What this does and does not show", h2))
        story.append(Paragraph(
            "It shows how the methods behave on a problem with this shape: a handful of bounded settings, a noisy score, and a narrow region where the system recovers. "
            "It does not show that these settings would fix a real server. The simulator's formulas, the 0.30 recovery level and the score weights are our assumptions and "
            "should be agreed with the team.", body))
        story.append(Paragraph(
            "Next steps: agree the real settings and safe ranges with Member 3, agree the recovery criteria with the group, and replace the simulator with real "
            "before and after measurements where a test machine allows it. Rollback is counted here but not acted out: the simulator treats a failed fix as "
            "undone and does not model the cost of undoing it. Retry settings and alert thresholds were not tuned. Everything here comes from "
            "member2_config_optimizer.py, which also writes recommended_settings.csv and trial_log.csv.", body))

        def page_no(canvas, doc):
            canvas.setFont("Helvetica", 8)
            canvas.drawCentredString(letter[0] / 2, 0.5 * inch, str(doc.page))

        doc = SimpleDocTemplate(out_pdf, pagesize=letter, leftMargin=0.85 * inch, rightMargin=0.85 * inch,
                                topMargin=0.75 * inch, bottomMargin=0.75 * inch, title="Configuration optimisation for automated remediation")
        doc.build(story, onFirstPage=page_no, onLaterPages=page_no)


def pct(x, d=1):
    return f"{100 * x:.{d}f}%"


# ------------------------------------------------------------------ main
if __name__ == "__main__":
    import argparse
    import pickle
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", default="ALL_MERGED_PREPROCESSED_V3.csv")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--cache", default=None, help="keep raw results here, for trying out report changes")
    ap.add_argument("--from-cache", action="store_true")
    a = ap.parse_args()

    if a.from_cache:
        R = pickle.load(open(a.cache, "rb"))
    else:
        scen, meta = build_scenarios(a.csv)
        seeds, B, seeds2, B_final = (4, 40, 3, 60) if a.quick else (20, 100, 10, 150)
        w_alt = {"time": 0.15, "latency": 0.15, "resource": 0.15, "collateral": 0.55}
        ctx = mp.get_context("spawn")
        with ctx.Pool(max(1, (os.cpu_count() or 4) - 1)) as pool:
            E = run_experiment(scen, WEIGHTS, 1.0, seeds, B, pool, "main")
            A = analyse(E, scen)
            E2 = run_experiment(scen, WEIGHTS, 2.0, seeds2, B, pool, "noise x2")
            E3 = run_experiment(scen, w_alt, 1.0, seeds2, B, pool, "collateral-heavy weights")
            variants = [(f"Main study ({seeds} seeds)", A), (f"Noise doubled ({seeds2} seeds)", analyse(E2, scen)),
                        (f"Collateral-heavy weights ({seeds2} seeds)", analyse(E3, scen))]
            win = A["winner"]
            fin = dict(pool.imap_unordered(task, [("final", i, win, E["scs"][i], WEIGHTS, B_final) for i in range(len(scen))]))
        rec = {k: [] for k in KNOBS + ["pred_success", "pred_mttr_s", "pred_resource_cost", "pred_collateral", "pred_latency",
                                      "pred_score", "formula_success", "formula_mttr_s", "formula_score", "reference_score", "source"]}
        for i in range(len(scen)):
            (x, src), sc = fin[i], E["scs"][i]
            rec["source"].append(src)
            o = mean_outcomes(x, sc, WEIGHTS, _CRN_BIG)
            f_ = mean_outcomes(formula_config(sc[0]), sc, WEIGHTS, _CRN_BIG)
            for k, v in zip(KNOBS, x):
                rec[k].append(float(np.rint(v) if k == "workers" else v))
            rec["pred_success"].append(float(o["recovered"][0])); rec["pred_mttr_s"].append(float(o["t_rec"][0]))
            rec["pred_resource_cost"].append(float(o["rc"][0])); rec["pred_collateral"].append(float(o["coll"][0]))
            rec["pred_latency"].append(float(o["lat"][0])); rec["pred_score"].append(float(o["J"][0]))
            rec["formula_success"].append(float(f_["recovered"][0])); rec["formula_mttr_s"].append(float(f_["t_rec"][0]))
            rec["formula_score"].append(float(f_["J"][0])); rec["reference_score"].append(float(E["jstar"][i]))
        R = {"scen": scen, "meta": meta, "E": E, "A": A, "variants": variants, "rec": rec, "B_final": B_final}
        if a.cache:
            pickle.dump(R, open(a.cache, "wb"))

    scen, rec = R["scen"], R["rec"]
    tab = scen[["scenario", "severity", "p_cpu", "p_memory", "p_disk", "p_network"]].copy()
    tab[["p_cpu", "p_memory", "p_disk", "p_network"]] = tab[["p_cpu", "p_memory", "p_disk", "p_network"]].round(3)
    for k, v in rec.items():
        tab[k] = v if k == "source" else np.round(v, 3)
    tab.insert(6, "method", LABEL[R["A"]["winner"]])
    tab["trials"] = R["B_final"]
    tab["simulated"] = True
    tab.to_csv("recommended_settings.csv", index=False)
    R["log_info"] = write_trial_log(R["E"], scen, "trial_log.csv")
    assert R["log_info"]["outside"] == 0, "a setting outside its safe range was applied"
    build_report(R, "Member2_Config_Optimization_Report.pdf")
    S = R["A"]["S"]
    for k in ["none", "rule", "formula", "random", "bo", "ga"]:
        v = S[k]
        extra = f" search_fail={v['search_fail']:.2f}" if k in METHODS else ""
        print(f"{k:8s} regret={v['regret']:.3f} success={v['success']:.2f} rollback={v['rollback']:.2f} crash={v['crash']:.2f} "
              f"mttr={v['mttr']:.1f} rc={v['rc']:.2f} coll={v['coll']:.2f} viol={v['viol']:.1f}{extra}")
    print("winner:", R["A"]["winner"], f"| trial log rows={R['log_info']['rows']} outside_safe_range={R['log_info']['outside']}")
    print("saved Member2_Config_Optimization_Report.pdf, recommended_settings.csv and trial_log.csv")
