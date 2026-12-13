"""
Member 1: Q-learning and contextual multi-armed bandits for choosing remediation settings.

Sits next to Member 2's tuner (member2_config_optimizer.py, imported unchanged: same simulator, scenarios, noise, score).
A learner picks from a menu of 36 approved settings (plus 'do nothing and escalate') and learns from simulated outcomes.
Everything printed or reported is a SIMULATED result.

run:    python member1_rl_bandits.py                      (stress levels read from recommended_settings.csv)
        python member1_rl_bandits.py ALL_MERGED_PREPROCESSED_V3.csv   (recompute stress levels from the dataset)
quick:  python member1_rl_bandits.py --quick
needs:  member2_config_optimizer.py, recommended_settings.csv and trial_log.csv (Member 2) in the same folder
writes: Member1_RL_Bandits_Report.pdf, avichal-rl-and-bandits.md, recommended_actions.csv, action_catalogue.csv,
        learning_curves.csv, trial_log_member1.csv and figures/
"""
import itertools
import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np
import pandas as pd
import member2_config_optimizer as m2

W0 = m2.WEIGHTS
THETA, LO, HI, KNOBS = m2.THETA, m2.LO, m2.HI, m2.KNOBS

# ------------------------------------------------------------------ action catalogue (36 actions)
K_LEVELS = [0.3, 0.5, 0.7, 0.9]    # target stress after capping, as a share of the recovery level
PRIOS = [0.1, 0.4, 0.7]            # priority for normal work
WORKERS = [2, 4, 8]
ARMS = list(itertools.product(range(len(K_LEVELS)), range(len(PRIOS)), range(len(WORKERS))))
ARM_INDEX = {a: i for i, a in enumerate(ARMS)}
NOOP = len(ARMS)                    # action 36: apply nothing and escalate to a human / another action type
NA = NOOP + 1
START = ARM_INDEX[(3, 1, 1)]        # Q-learning starts from the mildest cap
MEM_SAFE, CPU_SAFE = 0.45, 0.18     # caps below these risk a kill / starve in the simulator (assumption)


def arm_config(a, p):
    """settings for catalogue action a under stress vector p. returns (6-vector, clipped count)"""
    if a == NOOP:
        return m2.no_action_config(), 0
    ki, pi, wi = ARMS[a]
    k = K_LEVELS[ki]
    want = np.where(p > k * THETA, k * THETA / np.maximum(p, 1e-9), 1.0)
    clipped = int((want < LO[0]).sum())
    caps = np.clip(want, LO[0], 1.0)
    return np.array([*caps, WORKERS[wi], PRIOS[pi]]), clipped


def safe_mask(p):
    """validator-style pre-selection filter: drop actions whose caps enter the kill / starve zone"""
    m = np.ones(NA, bool)
    for a in range(NOOP):
        c, _ = arm_config(a, p)
        m[a] = (c[1] >= MEM_SAFE) and (c[0] >= CPU_SAFE)
    return m                        # the no-action / escalate entry is always allowed


class World:
    """one set of scenarios + score weights + noise level, with all lookup tables"""

    def __init__(self, scen, weights=None, noise_scale=1.0, jstar=None):
        self.scen = scen.reset_index(drop=True)
        self.w = weights or W0
        self.n = len(scen)
        self.p = np.array([[r.p_cpu, r.p_memory, r.p_disk, r.p_network] for r in scen.itertuples()])
        self.sigma = np.array([r.sigma * noise_scale for r in scen.itertuples()])
        self.sc = [(self.p[i], self.sigma[i]) for i in range(self.n)]
        self.cfg = np.zeros((self.n, NA, 6))
        self.clip = np.zeros((self.n, NA), int)
        self.mask = np.zeros((self.n, NA), bool)
        for i in range(self.n):
            self.mask[i] = safe_mask(self.p[i])
            for a in range(NA):
                self.cfg[i, a], self.clip[i, a] = arm_config(a, self.p[i])
        # true (64 fixed draws) outcome of every action in every scenario
        keys = ["J", "recovered", "t_rec", "rc", "coll", "crash"]
        self.T = {k: np.zeros((NA, self.n)) for k in keys}
        for i in range(self.n):
            o = m2.mean_outcomes(self.cfg[i], self.sc[i], self.w)
            for k in keys:
                self.T[k][:, i] = o[k]
        self.jstar = jstar if jstar is not None else np.array([m2.find_oracle(s, self.w)[1] for s in self.sc])
        self.rng_noise = None

    def pull(self, i, a, rng):
        """one simulator trial. returns dict of outcome scalars"""
        o = m2.simulate(self.cfg[i, a], self.p[i], self.sigma[i], m2.draw_noise(rng, 1), self.w)
        return {k: float(v[0, 0]) for k, v in o.items()}

    def fixed(self, cfgs, i, noise):
        return m2.mean_outcomes(np.atleast_2d(cfgs), self.sc[i], self.w, noise)


LOGK = ["worst_before", "worst_after", "recovered", "crash", "t_rec", "lat", "rc", "coll", "J"]


# ------------------------------------------------------------------ per-scenario bandits (protocol A)
class UCB1:
    def __init__(self, c=0.3, safe=None):
        self.c, self.safe = c, safe
        self.n, self.s = np.zeros(NA), np.zeros(NA)

    def pick(self, t, rng, ctx=None):
        ok = np.ones(NA, bool) if self.safe is None else self.safe
        un = np.where((self.n == 0) & ok)[0]
        if len(un):
            return int(rng.choice(un))
        mean = self.s / np.maximum(self.n, 1)             # mean reward (= -J)
        u = mean + self.c * np.sqrt(2 * np.log(max(t, 2)) / np.maximum(self.n, 1))
        return int(np.argmax(np.where(ok, u, -np.inf)))

    def update(self, a, r, ctx=None):
        self.n[a] += 1; self.s[a] += r

    def best(self, ctx=None):
        ok = np.ones(NA, bool) if self.safe is None else self.safe
        mean = np.where(self.n > 0, self.s / np.maximum(self.n, 1), -np.inf)
        return int(np.argmax(np.where(ok, mean, -np.inf)))


class GaussTS:
    """Thompson sampling with a Gaussian posterior on each action's mean reward"""

    def __init__(self, s=0.2, n0=1.0, safe=None):
        self.s, self.n0, self.safe = s, n0, safe
        self.n, self.sm = np.zeros(NA), np.zeros(NA)

    def post(self):
        return self.sm / (self.n0 + self.n), self.s / np.sqrt(self.n0 + self.n)   # prior mean 0 = best possible

    def pick(self, t, rng, ctx=None):
        ok = np.ones(NA, bool) if self.safe is None else self.safe
        mu, sd = self.post()
        return int(np.argmax(np.where(ok, rng.normal(mu, sd), -np.inf)))

    def update(self, a, r, ctx=None):
        self.n[a] += 1; self.sm[a] += r

    def best(self, ctx=None):
        ok = np.ones(NA, bool) if self.safe is None else self.safe
        mean = np.where(self.n > 0, self.sm / np.maximum(self.n, 1), -np.inf)
        return int(np.argmax(np.where(ok, mean, -np.inf)))


class EpsGreedy:
    def __init__(self, eps=0.1, safe=None):
        self.eps, self.safe = eps, safe
        self.n, self.s = np.zeros(NA), np.zeros(NA)

    def pick(self, t, rng, ctx=None):
        ok = np.ones(NA, bool) if self.safe is None else self.safe
        if rng.random() < self.eps:
            return int(rng.choice(np.where(ok)[0]))
        mean = np.where(self.n > 0, self.s / np.maximum(self.n, 1), 0.0)   # optimistic start (0 = best possible)
        return int(np.argmax(np.where(ok, mean, -np.inf)))

    def update(self, a, r, ctx=None):
        self.n[a] += 1; self.s[a] += r

    def best(self, ctx=None):
        ok = np.ones(NA, bool) if self.safe is None else self.safe
        mean = np.where(self.n > 0, self.s / np.maximum(self.n, 1), -np.inf)
        return int(np.argmax(np.where(ok, mean, -np.inf)))


# ------------------------------------------------------------------ contextual bandits (protocol B / C)
def features(p):
    p = np.asarray(p, float)
    pm = p.max()
    return np.array([1.0, *p, pm, pm * pm, max(p[1] - 0.3, 0), max(p[0] - 0.3, 0), (p > 0.3).sum() / 4.0])


NF = len(features(np.zeros(4)))


class LinUCB:
    """disjoint linear model per action: reward ~ theta_a . features(context)"""

    def __init__(self, alpha=0.1, lam=1.0, thompson=False, v=0.1):
        self.alpha, self.lam, self.ts, self.v = alpha, lam, thompson, v
        self.Ainv = np.tile(np.eye(NF) / lam, (NA, 1, 1))
        self.b = np.zeros((NA, NF))

    def theta(self):
        return np.einsum("aij,aj->ai", self.Ainv, self.b)

    def pick(self, t, rng, ctx, safe=None):
        phi = features(ctx)
        th = self.theta()
        if self.ts:
            L = np.linalg.cholesky(self.Ainv + 1e-9 * np.eye(NF))
            th = th + self.v * np.einsum("aij,aj->ai", L, rng.standard_normal((NA, NF)))
            sc = th @ phi
        else:
            sc = th @ phi + self.alpha * np.sqrt(np.einsum("i,aij,j->a", phi, self.Ainv, phi))
        if safe is not None:
            sc = np.where(safe, sc, -np.inf)
        return int(np.argmax(sc))

    def update(self, a, r, ctx):
        phi = features(ctx)
        Ai = self.Ainv[a]
        Av = Ai @ phi
        self.Ainv[a] = Ai - np.outer(Av, Av) / (1.0 + phi @ Av)      # Sherman-Morrison
        self.b[a] += r * phi

    def best(self, ctx, safe=None):
        sc = self.theta() @ features(ctx)
        if safe is not None:
            sc = np.where(safe, sc, -np.inf)
        return int(np.argmax(sc))


# ------------------------------------------------------------------ Q-learning on the action lattice
# state = (context bucket, setting level triple). moves change one level or commit.
MOVES = ["tighter cap", "looser cap", "more priority", "less priority", "more workers", "fewer workers", "commit"]
NM = len(MOVES)
H_EP = 8


def move(a, m):
    ki, pi, wi = ARMS[a]
    if m == 0: ki = max(ki - 1, 0)
    if m == 1: ki = min(ki + 1, len(K_LEVELS) - 1)
    if m == 2: pi = min(pi + 1, len(PRIOS) - 1)
    if m == 3: pi = max(pi - 1, 0)
    if m == 4: wi = min(wi + 1, len(WORKERS) - 1)
    if m == 5: wi = max(wi - 1, 0)
    return ARM_INDEX[(ki, pi, wi)]


def bucket(p):
    """coarse context for the tabular agent: which resources are stressed and how badly"""
    mask = sum(1 << j for j in range(4) if p[j] > 0.3)
    pm = p.max()
    sev = 0 if pm < 0.5 else (1 if pm < 0.9 else 2)
    return mask * 3 + sev


NB = 16 * 3


class QAgent:
    """tabular Q-learning. reward for a move = drop in observed score (previous J minus new J);
    commit ends the episode with reward 0, so the return adds up to the total improvement."""

    def __init__(self, alpha=0.3, gamma=0.95, eps0=1.0, eps_min=0.1, decay=0.97, contextual=False, safe_on=False):
        self.al, self.g, self.e0, self.em, self.dec = alpha, gamma, eps0, eps_min, decay
        self.ctx, self.safe_on = contextual, safe_on
        self.Q = np.zeros((NB if contextual else 1, NA, NM))
        self.eps = eps0

    def b(self, p):
        return bucket(p) if self.ctx else 0

    def legal(self, a, safe):
        ok = np.ones(NM, bool)
        for m in range(NM - 1):
            nxt = move(a, m)
            if nxt == a or (self.safe_on and safe is not None and not safe[nxt]):
                ok[m] = False
        return ok

    def greedy_rollout(self, p, safe=None):
        if self.safe_on and safe is not None and not safe[START]:
            return NOOP                      # even the mildest start is unsafe here: escalate instead of acting
        a, seen = START, {START}
        for _ in range(H_EP):
            ok = self.legal(a, safe)
            q = np.where(ok, self.Q[self.b(p), a], -np.inf)
            q[-1] = self.Q[self.b(p), a, -1]
            m = int(np.argmax(q))
            if m == NM - 1:
                break
            nxt = move(a, m)
            if nxt in seen:
                break
            a = nxt; seen.add(a)
        return a

    def end_episode(self):
        self.eps = max(self.em, self.eps * self.dec)


def run_q_episode(agent, world, i, rng, budget_left, log=None, safe=None):
    """one learning episode on scenario i. returns list of (arm, outcome dict) for every trial used"""
    p = world.p[i]
    b = agent.b(p)
    a = START
    used = []
    if agent.safe_on and safe is not None and not safe[START]:
        o = world.pull(i, NOOP, rng)
        agent.end_episode()
        return [(NOOP, o)]
    o = world.pull(i, a, rng); used.append((a, o))
    j_prev = o["J"]
    for step in range(H_EP):
        if len(used) >= budget_left:
            break
        ok = agent.legal(a, safe)
        if rng.random() < agent.eps:
            m = int(rng.choice(np.where(np.append(ok[:-1], True))[0]))
        else:
            q = np.where(ok, agent.Q[b, a], -np.inf); q[-1] = agent.Q[b, a, -1]
            m = int(np.argmax(q))
        if m == NM - 1:
            agent.Q[b, a, m] += agent.al * (0.0 - agent.Q[b, a, m])
            break
        nxt = move(a, m)
        o = world.pull(i, nxt, rng); used.append((nxt, o))
        r = j_prev - o["J"]
        done = step == H_EP - 1
        tgt = r + (0 if done else agent.g * agent.Q[b, nxt].max())
        agent.Q[b, a, m] += agent.al * (tgt - agent.Q[b, a, m])
        a, j_prev = nxt, o["J"]
    agent.end_episode()
    return used


# ------------------------------------------------------------------ protocol A: one scenario at a time, 100 trials
def make_agent(name, params, world, i=None):
    safe = world.mask[i] if (i is not None and name.endswith("_safe")) else None
    base = name.replace("_safe", "")
    if base == "ucb":
        return UCB1(params["ucb"]["c"], safe)
    if base == "ts":
        return GaussTS(params["ts"]["s"], 1.0, safe)
    if base == "eps":
        return EpsGreedy(params["eps"]["eps"], safe)
    if base == "q":
        return QAgent(params["q"]["alpha"], 0.95, 1.0, 0.1, params["q"]["decay"], False, name.endswith("_safe"))
    raise ValueError(name)


def run_A(world, name, params, i, seed, B=100):
    """returns arms (B,), outcome matrix (B, len(LOGK)), recommended arm after every trial (B,)"""
    rng = np.random.default_rng(seed)
    ag = make_agent(name, params, world, i)
    arms, outs, rec = [], [], []
    base = name.replace("_safe", "")
    if base == "q":
        safe = world.mask[i] if name.endswith("_safe") else None
        cur = ag.greedy_rollout(world.p[i], safe)
        while len(arms) < B:
            used = run_q_episode(ag, world, i, rng, B - len(arms), safe=safe)
            cur = ag.greedy_rollout(world.p[i], safe)
            for a, o in used:
                arms.append(a); outs.append([o[k] for k in LOGK]); rec.append(cur)
    else:
        for t in range(1, B + 1):
            a = ag.pick(t, rng)
            o = world.pull(i, a, rng)
            ag.update(a, -o["J"])
            arms.append(a); outs.append([o[k] for k in LOGK]); rec.append(ag.best())
    return np.array(arms), np.array(outs), np.array(rec)


def eval_arm(world, i, a):
    return {k: float(world.T[k][a, i]) for k in world.T}


def run_A_all(world, name, params, seeds, B=100, seed0=0):
    n = world.n
    res = {"arms": np.zeros((n, seeds, B), int), "outs": np.zeros((n, seeds, B, len(LOGK))),
           "rec": np.zeros((n, seeds, B), int)}
    for i in range(n):
        for s in range(seeds):
            a, o, r = run_A(world, name, params, i, seed0 + 1000 * i + s, B)
            res["arms"][i, s], res["outs"][i, s], res["rec"][i, s] = a, o, r
    return res


# ------------------------------------------------------------------ protocol B / C: a stream of incidents, one shared agent
def make_pooled(name, params, world=None):
    if name == "linucb":
        return LinUCB(params["linucb"]["alpha"], params["linucb"]["lam"])
    if name == "linucb_safe":
        return LinUCB(params["linucb"]["alpha"], params["linucb"]["lam"])
    if name == "lints":
        return LinUCB(thompson=True, v=params["lints"]["v"], lam=params["lints"]["lam"])
    if name == "ucb_pooled":
        return UCB1(params["ucb"]["c"])
    if name == "q_pooled":
        pq = params.get("q_pooled", params["q"])
        return QAgent(pq["alpha"], 0.95, 1.0, 0.1, pq["decay"], True)
    raise ValueError(name)


def greedy_arms(world, name, ag, idx):
    out = []
    for i in idx:
        if name in ("linucb", "lints"):
            out.append(ag.best(world.p[i]))
        elif name == "linucb_safe":
            out.append(ag.best(world.p[i], world.mask[i]))
        elif name == "ucb_pooled":
            out.append(ag.best())
        elif name == "q_pooled":
            out.append(ag.greedy_rollout(world.p[i]))
    return np.array(out)


def run_stream(world, name, params, train_idx, eval_idx, T, seed, every=90):
    """agent sees T incidents drawn from train_idx; policy is scored on eval_idx at checkpoints.
    returns checkpoints, regret at checkpoints, plus per-trial recovered/crash/J of the training stream"""
    rng = np.random.default_rng(seed)
    ag = make_pooled(name, params, world)
    ck, reg, stream = [], [], []
    nxt = every
    t = 0
    isq = name == "q_pooled"

    def snapshot():
        arms = greedy_arms(world, name, ag, eval_idx)
        ck.append(t)
        reg.append(float(np.mean([world.T["J"][a, i] - world.jstar[i] for a, i in zip(arms, eval_idx)])))
        return arms

    while t < T:
        i = int(rng.choice(train_idx))
        if isq:
            used = run_q_episode(ag, world, i, rng, T - t)
            for a, o in used:
                stream.append([o["recovered"], o["crash"], o["J"]])
            t += len(used)
        else:
            a = ag.pick(t + 1, rng, world.p[i], world.mask[i]) if name == "linucb_safe" else \
                (ag.pick(t + 1, rng, world.p[i]) if name != "ucb_pooled" else ag.pick(t + 1, rng))
            o = world.pull(i, a, rng)
            ag.update(a, -o["J"], world.p[i]) if name != "ucb_pooled" else ag.update(a, -o["J"])
            stream.append([o["recovered"], o["crash"], o["J"]])
            t += 1
        if t >= nxt or t >= T:
            snapshot()
            nxt = (t // every + 1) * every
    final = greedy_arms(world, name, ag, eval_idx)
    return np.array(ck), np.array(reg), np.array(stream), final


import pickle, time, json, sys
from scipy.stats import wilcoxon

LAB = {"ucb": "UCB1 bandit", "ts": "Thompson sampling bandit", "eps": "Epsilon-greedy bandit", "q": "Q-learning",
       "ucb_safe": "UCB1 + safety filter", "q_safe": "Q-learning + safety filter",
       "linucb": "LinUCB contextual bandit", "lints": "Linear Thompson contextual bandit",
       "ucb_pooled": "UCB1 (no context, shared)", "q_pooled": "Q-learning (shared, bucketed context)",
       "linucb_safe": "LinUCB + safety filter",
       "none": "No action", "rule": "Simple rule (cap to 50%)", "formula": "Formula rule"}
A_METHODS = ["ucb", "ts", "eps", "q", "ucb_safe", "q_safe"]
B_METHODS = ["linucb", "lints", "ucb_pooled", "q_pooled", "linucb_safe"]
C_METHODS = ["linucb", "lints", "ucb_pooled", "q_pooled"]
FAMILIES = ["cpu_saturation", "memory_pressure", "disk_io_heavy", "network_flood", "multi_resource", "cpu_bursts"]
MARKS = (20, 30, 40, 60, 100)


def load_scen(dataset=None, rec="recommended_settings.csv"):
    if dataset:
        scen, meta = m2.build_scenarios(dataset)
        return scen, "dataset " + os.path.basename(dataset)
    rs = pd.read_csv(rec)
    scen = pd.DataFrame({"scenario": rs.scenario, "severity": rs.severity, "p_cpu": rs.p_cpu, "p_memory": rs.p_memory,
                         "p_disk": rs.p_disk, "p_network": rs.p_network,
                         "sigma": np.where(rs.scenario == "cpu_bursts", 0.15, 0.06)})
    return scen, "stress levels read from " + os.path.basename(rec) + " (Member 2 output, rounded to 3 decimals)"


def baselines(world):
    out = {}
    for k, f in [("none", lambda p: m2.no_action_config()), ("rule", m2.rule_config), ("formula", m2.formula_config)]:
        rows = [world.fixed(f(world.p[i]), i, None) for i in range(world.n)]
        out[k] = {m: np.array([r[m][0] for r in rows]) for m in ["J", "recovered", "t_rec", "rc", "coll", "crash"]}
    return out


def summarise_A(world, res):
    """final-recommendation metrics, search-cost metrics and curves for one method (protocol A)"""
    n, S, B = res["arms"].shape
    rec = res["rec"]
    fin = rec[:, :, -1]
    g = lambda k: np.array([[world.T[k][fin[i, s], i] for s in range(S)] for i in range(n)])
    J = g("J")
    out = {"regret": float((J - world.jstar[:, None]).mean()),
           "regret_by_scen": (J - world.jstar[:, None]).mean(axis=1),
           "regret_seed": (J - world.jstar[:, None]).mean(axis=0),
           "success": float(g("recovered").mean()), "mttr": float(g("t_rec").mean()), "rc": float(g("rc").mean()),
           "coll": float(g("coll").mean()), "crash": float(g("crash").mean())}
    out["rollback"] = 1 - out["success"]
    ob = res["outs"]
    out["search_fail"] = float(1 - ob[..., LOGK.index("recovered")].mean())
    out["search_crash"] = float(ob[..., LOGK.index("crash")].mean())
    out["reward_curve"] = -ob[..., LOGK.index("J")].mean(axis=(0, 1))
    clip = np.array([[world.clip[i, res["arms"][i, s]].sum() for s in range(S)] for i in range(n)])
    out["clipped"] = float(clip.mean())
    best_arm_J = world.T["J"].min(axis=0)
    out["near_best_arm"] = float((J <= best_arm_J[:, None] + 0.05).mean())
    out["is_best_arm"] = float((J <= best_arm_J[:, None] + 1e-9).mean())
    curve = np.zeros((n, S, B))
    for i in range(n):
        for s in range(S):
            curve[i, s] = world.T["J"][rec[i, s], i] - world.jstar[i]
    per_seed = curve.mean(axis=0)
    out["curve"] = per_seed.mean(axis=0)
    out["curve_ci"] = 1.96 * per_seed.std(axis=0, ddof=1) / np.sqrt(S)
    out["regret_at"] = {t: float(curve[:, :, t - 1].mean()) for t in MARKS}
    out["by_scen_at"] = {t: curve[:, :, t - 1].mean(axis=1) for t in MARKS}
    out["within"] = {t: float((curve[:, :, t - 1] <= 0.05).mean()) for t in (30, 60, 100)}
    out["viol"] = 0.0     # every applied setting is inside the safe range by construction (checked in the log)
    return out


def stage_A(world, params, seeds, B, extra_methods=()):
    R = {}
    for m in list(A_METHODS) + list(extra_methods):
        t = time.time()
        R[m] = run_A_all(world, m, params, seeds, B)
        print(f"  A {m}: {time.time() - t:.0f}s", flush=True)
    return R


def stage_B(world, params, seeds, T):
    idx = np.arange(world.n)
    R = {}
    for m in B_METHODS:
        t = time.time()
        runs = [run_stream(world, m, params, idx, idx, T, 7000 + s) for s in range(seeds)]
        ck = runs[0][0]
        R[m] = {"ck": ck, "reg": np.array([r[1] for r in runs]), "stream": np.array([r[2][:T] for r in runs]),
                "final": np.array([r[3] for r in runs])}
        print(f"  B {m}: {time.time() - t:.0f}s", flush=True)
    return R


def stage_C(world, params, seeds, T_per):
    R = {m: np.zeros((len(FAMILIES), seeds)) for m in C_METHODS}
    R["_per_scen"] = {m: np.zeros((world.n, seeds)) for m in C_METHODS}
    fam = world.scen["scenario"].values
    for f, name in enumerate(FAMILIES):
        te = np.where(fam == name)[0]
        tr = np.where(fam != name)[0]
        for m in C_METHODS:
            for s in range(seeds):
                _, reg, _, final = run_stream(world, m, params, tr, te, T_per * len(tr), 9000 + 31 * f + s)
                R[m][f, s] = reg[-1]
                for a, i in zip(final, te):
                    R["_per_scen"][m][i, s] = world.T["J"][a, i] - world.jstar[i]
        print(f"  C fold {name}", flush=True)
    return R


def member2_from_log(world, path="trial_log.csv", marks=MARKS):
    """re-judge Member 2's search methods from their trial log with the same fixed draws and reference scores"""
    df = pd.read_csv(path, usecols=["scenario", "severity", "method", "seed", "trial", "cpu_cap", "mem_cap", "io_cap",
                                    "net_cap", "workers", "priority", "score"])
    key = {(r.scenario, r.severity): i for i, r in enumerate(world.scen.itertuples())}
    out = {}
    for meth, d in df.groupby("method"):
        reg = {t: np.zeros((world.n, 0)) for t in marks}
        tmp = {t: [[] for _ in range(world.n)] for t in marks}
        for (sc, sv, sd), g in d.groupby(["scenario", "severity", "seed"]):
            i = key[(sc, sv)]
            g = g.sort_values("trial")
            X = g[["cpu_cap", "mem_cap", "io_cap", "net_cap", "workers", "priority"]].to_numpy()
            y = g["score"].to_numpy()
            idx = [int(np.argmin(y[:t])) for t in marks]
            J = world.fixed(X[idx], i, None)["J"]
            for t, j in zip(marks, J):
                tmp[t][i].append(j - world.jstar[i])
        out[meth] = {t: np.array([np.mean(tmp[t][i]) for i in range(world.n)]) for t in marks}
    return out


def paired_tests(world, A, S_m2, cmp_methods):
    rows = []
    for a in cmp_methods:
        for b, bname in [("Bayesian optimisation", "Bayesian optimisation"), ("Genetic algorithm", "Genetic algorithm"),
                         ("Random search", "Random search")]:
            for t in (30, 100):
                xa = A[a]["by_scen_at"][t]; xb = S_m2[b][t]
                try:
                    pv = float(wilcoxon(xa, xb).pvalue)
                except ValueError:
                    pv = float("nan")
                rows.append((a, bname, t, float(xa.mean() - xb.mean()), pv))
    return rows


def recommended_table(world, params, T_long=3600, seed=777):
    """final lookup table: long run of the shared LinUCB, plus the safety-filtered variant, judged on 400 fresh draws"""
    idx = np.arange(world.n)
    arms, safe_arms, qarms = {}, {}, {}
    for nm, store in [("linucb", arms), ("linucb_safe", safe_arms), ("q_pooled", qarms)]:
        _, _, _, fin = run_stream(world, nm, params, idx, idx, T_long, seed)
        store[nm] = fin
    big = m2._CRN_BIG
    rows = []
    for i, r in enumerate(world.scen.itertuples()):
        a = int(arms["linucb"][i]); sa = int(safe_arms["linucb_safe"][i]); qa = int(qarms["q_pooled"][i])
        o = {nm: {k: float(v[0]) for k, v in world.fixed(world.cfg[i, x], i, big).items()} for nm, x in
             [("rl", a), ("safe", sa), ("q", qa)]}
        fo = {k: float(v[0]) for k, v in world.fixed(m2.formula_config(world.p[i]), i, big).items()}
        ko = ARMS[a][0] if a != NOOP else None
        rows.append({"scenario": r.scenario, "severity": r.severity, "p_cpu": r.p_cpu, "p_memory": r.p_memory,
                     "p_disk": r.p_disk, "p_network": r.p_network, "method": "LinUCB contextual bandit",
                     "action_id": a, "target_share_of_recovery_level": (K_LEVELS[ko] if ko is not None else np.nan),
                     "cpu_cap": round(world.cfg[i, a, 0], 3), "mem_cap": round(world.cfg[i, a, 1], 3),
                     "io_cap": round(world.cfg[i, a, 2], 3), "net_cap": round(world.cfg[i, a, 3], 3),
                     "workers": int(world.cfg[i, a, 4]), "priority": world.cfg[i, a, 5],
                     "pred_success": round(o["rl"]["recovered"], 3), "pred_mttr_s": round(o["rl"]["t_rec"], 2),
                     "pred_resource_cost": round(o["rl"]["rc"], 3), "pred_collateral": round(o["rl"]["coll"], 3),
                     "pred_score": round(o["rl"]["J"], 3), "pred_crash": round(o["rl"]["crash"], 3),
                     "safe_action_id": sa, "safe_mem_cap": round(world.cfg[i, sa, 1], 3),
                     "safe_cpu_cap": round(world.cfg[i, sa, 0], 3),
                     "safe_pred_success": round(o["safe"]["recovered"], 3), "safe_pred_score": round(o["safe"]["J"], 3),
                     "q_action_id": qa, "q_pred_success": round(o["q"]["recovered"], 3),
                     "q_pred_score": round(o["q"]["J"], 3),
                     "formula_success": round(fo["recovered"], 3), "formula_score": round(fo["J"], 3),
                     "reference_score": round(float(world.jstar[i]), 3),
                     "consider_other_action": bool(o["rl"]["recovered"] < 0.8), "trials": T_long, "simulated": True})
    return pd.DataFrame(rows)




def ps(p):
    return "< 0.0001" if p < 1e-4 else f"{p:.4f}"


def pc(x, d=1):
    return f"{100 * x:.{d}f}%"


# ------------------------------------------------------------------ files
def write_catalogue(path):
    rows = []
    for a, (ki, pi, wi) in enumerate(ARMS):
        rows.append({"action_id": a, "cap_target_share_of_recovery_level": K_LEVELS[ki], "priority": PRIOS[pi],
                     "workers": WORKERS[wi],
                     "meaning": f"cap every resource whose stress is above {K_LEVELS[ki]:.1f} x {THETA:.2f} so its stress lands there; "
                                f"priority {PRIOS[pi]}; {WORKERS[wi]} workers"})
    rows.append({"action_id": NOOP, "cap_target_share_of_recovery_level": np.nan, "priority": 0.5, "workers": 4,
                 "meaning": "no tuning: leave every cap at 100% and escalate to a human or a different action type (e.g. restart)"})
    pd.DataFrame(rows).to_csv(path, index=False)


def write_trial_log(world, R, path, seeds_logged):
    frames = []
    names = {"ucb": "UCB1 bandit", "ts": "Thompson sampling bandit", "eps": "Epsilon-greedy bandit", "q": "Q-learning",
             "ucb_safe": "UCB1 + safety filter", "q_safe": "Q-learning + safety filter"}
    for m, res in R.items():
        n, S, B = res["arms"].shape
        for i in range(n):
            for s in range(min(S, seeds_logged)):
                a = res["arms"][i, s]
                cfg = world.cfg[i, a]
                o = res["outs"][i, s]
                d = pd.DataFrame(cfg, columns=KNOBS)
                d.insert(0, "action_id", a)
                d.insert(0, "trial", np.arange(1, B + 1))
                d.insert(0, "seed", s)
                d.insert(0, "method", names[m])
                d.insert(0, "severity", world.scen["severity"].iloc[i])
                d.insert(0, "scenario", world.scen["scenario"].iloc[i])
                d["safety_filter_on"] = m.endswith("_safe")
                d["clipped_settings"] = world.clip[i, a]
                d["safety_check"] = np.where(d["clipped_settings"] > 0, "clipped to safe range", "passed")
                d["within_safe_range"] = ~((cfg < LO - 1e-9) | (cfg > HI + 1e-9)).any(axis=1)
                for k, nm in zip(LOGK, ["worst_stress_before", "worst_stress_after", "recovered", "crashed",
                                        "recovery_time_s", "latency", "resource_cost", "collateral", "score"]):
                    d[nm] = o[:, LOGK.index(k)]
                d["rollback_needed"] = 1 - d["recovered"].astype(int)
                d["recommended_action_after_trial"] = res["rec"][i, s]
                d["simulated"] = True
                frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    df["workers"] = df["workers"].astype(int)
    for c in ["recovered", "crashed"]:
        df[c] = df[c].astype(int)
    df.round(4).to_csv(path, index=False)
    return {"rows": len(df), "outside": int((~df["within_safe_range"]).sum()),
            "clipped": int((df["clipped_settings"] > 0).sum())}


# ------------------------------------------------------------------ analysis helpers
def collect(world, A, B, C, Rb, rec):
    S = A["S"]
    d = {"S": S, "base": A["base"], "m2": A["m2"], "B": B, "C": C, "Rb": Rb, "rec": rec}
    base = A["base"]
    d["bsum"] = {k: {"regret": float((v["J"] - world.jstar).mean()), "success": float(v["recovered"].mean()),
                     "mttr": float(v["t_rec"].mean()), "rc": float(v["rc"].mean()), "coll": float(v["coll"].mean()),
                     "crash": float(v["crash"].mean()), "by_scen": v["J"] - world.jstar} for k, v in base.items()}
    d["random_arm"] = float((world.T["J"] - world.jstar[None, :]).mean())
    d["best_arm"] = float((world.T["J"].min(0) - world.jstar).mean())
    d["best_single"] = float(world.T["J"].mean(1).min() - world.jstar.mean())
    d["best_single_id"] = int(np.argmin(world.T["J"].mean(1)))
    d["tests"] = paired_tests(world, S, A["m2"], ["eps", "ucb", "ts", "q"])
    d["m2reg"] = {k: {t: float(v[t].mean()) for t in MARKS} for k, v in A["m2"].items()}
    # shared-bandit tests across seeds
    fin = {m: B[m]["reg"][:, -1] for m in B}
    def wt(a, b):
        try:
            return float(wilcoxon(fin[a], fin[b]).pvalue)
        except ValueError:
            return float("nan")
    d["B_tests"] = {("linucb", "ucb_pooled"): (float(fin["linucb"].mean() - fin["ucb_pooled"].mean()), wt("linucb", "ucb_pooled")),
                    ("lints", "ucb_pooled"): (float(fin["lints"].mean() - fin["ucb_pooled"].mean()), wt("lints", "ucb_pooled")),
                    ("linucb", "lints"): (float(fin["linucb"].mean() - fin["lints"].mean()), wt("linucb", "lints"))}
    fam = world.scen["scenario"].values
    d["C_formula"] = [float(d["bsum"]["formula"]["by_scen"][fam == f].mean()) for f in FAMILIES]
    d["C_bestsingle"] = None
    return d


def figures(world, d, tmp):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    S = d["S"]
    col = {"ucb": "#4c78a8", "ts": "#72b7b2", "eps": "#54a24b", "q": "#e17c05", "ucb_safe": "#9d9d9d", "q_safe": "#b279a2"}
    paths = {}
    # fig 1: regret and reward curves
    f1 = os.path.join(tmp, "f1.png")
    fig, ax = plt.subplots(1, 2, figsize=(9.6, 3.9))
    x = np.arange(1, 101)
    for m in ["eps", "ucb", "ts", "q"]:
        ax[0].plot(x, S[m]["curve"], color=col[m], label=LAB[m])
        ax[0].fill_between(x, np.maximum(S[m]["curve"] - S[m]["curve_ci"], 1e-3), S[m]["curve"] + S[m]["curve_ci"], color=col[m], alpha=0.15)
    mc = {"Bayesian optimisation": "#1f3b73", "Genetic algorithm": "#8c510a", "Random search": "#666666"}
    for k, v in d["m2reg"].items():
        ax[0].plot(list(v), list(v.values()), ls="--", marker="o", ms=3, color=mc[k], lw=1, label=k + " (Member 2)")
    ax[0].axhline(d["bsum"]["formula"]["regret"], color="k", ls=":", lw=1, label="Formula rule")
    ax[0].set_yscale("log"); ax[0].set_yticks([0.03, 0.05, 0.1, 0.2, 0.5, 1.0]); ax[0].set_yticklabels(["0.03", "0.05", "0.1", "0.2", "0.5", "1.0"])
    ax[0].minorticks_off(); ax[0].set_ylim(0.025, 1.8)
    ax[0].set_xlabel("simulator trials used"); ax[0].set_ylabel("regret (lower is better, log)")
    ax[0].set_title("Regret of the recommended action", fontsize=10); ax[0].legend(fontsize=6.5, ncol=2)
    k = 5
    for m in ["eps", "ucb", "ts", "q"]:
        r = S[m]["reward_curve"]
        sm = np.convolve(r, np.ones(k) / k, mode="valid")
        ax[1].plot(np.arange(k, 101), sm, color=col[m], label=LAB[m])
    ax[1].set_xlabel("simulator trials used"); ax[1].set_ylabel("average reward of the action tried (= minus score)")
    ax[1].set_title("Reward curve during the search (5-trial average)", fontsize=10); ax[1].legend(fontsize=7)
    fig.tight_layout(); fig.savefig(f1, dpi=150); plt.close(fig); paths["f1"] = f1
    # fig 2: pooled
    f2 = os.path.join(tmp, "f2.png")
    fig, ax = plt.subplots(figsize=(8.4, 3.7))
    B = d["B"]
    bc = {"linucb": "#4c78a8", "lints": "#72b7b2", "ucb_pooled": "#9d9d9d", "q_pooled": "#e17c05", "linucb_safe": "#b279a2"}
    for m in B_METHODS:
        mu = B[m]["reg"].mean(0); ci = 1.96 * B[m]["reg"].mean(0) * 0
        ci = 1.96 * B[m]["reg"].std(0, ddof=1) / np.sqrt(B[m]["reg"].shape[0])
        ax.plot(B[m]["ck"], mu, color=bc[m], label=LAB[m])
        ax.fill_between(B[m]["ck"], np.maximum(mu - ci, 1e-3), mu + ci, color=bc[m], alpha=0.15)
    ax.axhline(d["bsum"]["formula"]["regret"], color="k", ls=":", lw=1, label="Formula rule")
    ax.axhline(d["best_single"], color="k", ls="--", lw=0.8, label="best single action (in hindsight)")
    ax.axhline(d["best_arm"], color="#aa0000", ls="--", lw=0.8, label="best action per scenario (in hindsight)")
    ax.set_yscale("log"); ax.set_yticks([0.02, 0.03, 0.05, 0.1, 0.2, 0.5]); ax.set_yticklabels(["0.02", "0.03", "0.05", "0.1", "0.2", "0.5"])
    ax.minorticks_off(); ax.set_ylim(0.015, 0.7)
    ax.set_xlabel("incidents seen (1,800 = 100 per scenario on average)"); ax.set_ylabel("average regret over the 18 scenarios")
    ax.set_title("One shared agent learning from a stream of incidents", fontsize=10); ax.legend(fontsize=7, ncol=2)
    fig.tight_layout(); fig.savefig(f2, dpi=150); plt.close(fig); paths["f2"] = f2
    # fig 3: held-out families
    f3 = os.path.join(tmp, "f3.png")
    fig, ax = plt.subplots(figsize=(8.4, 3.6))
    C = d["C"]
    ms = ["linucb", "lints", "ucb_pooled", "q_pooled"]
    w = 0.16
    for j, m in enumerate(["formula"] + ms):
        vals = d["C_formula"] if m == "formula" else C[m].mean(axis=1)
        ax.bar(np.arange(6) + (j - 2) * w, vals, w, color=({"formula": "#555555", **bc})[m], label=LAB[m])
    ax.set_xticks(np.arange(6)); ax.set_xticklabels([f.replace("_", " ") for f in FAMILIES], rotation=12, fontsize=8)
    ax.set_ylabel("regret on the unseen scenario type"); ax.set_title("Zero trials on the new problem type (trained on the other five)", fontsize=10)
    ax.legend(fontsize=7, ncol=2); fig.tight_layout(); fig.savefig(f3, dpi=150); plt.close(fig); paths["f3"] = f3
    # fig 4: regret by scenario family (A)
    f4 = os.path.join(tmp, "f4.png")
    fig, ax = plt.subplots(figsize=(8.4, 3.5))
    fam = world.scen["scenario"].values
    keys = ["formula", "eps", "ucb", "q"]
    for j, m in enumerate(keys):
        by = d["bsum"]["formula"]["by_scen"] if m == "formula" else S[m]["regret_by_scen"]
        ax.bar(np.arange(6) + (j - 1.5) * 0.2, [by[fam == f].mean() for f in FAMILIES], 0.2,
               color=({"formula": "#555555", **col})[m], label=LAB[m])
    ax.set_xticks(np.arange(6)); ax.set_xticklabels([f.replace("_", " ") for f in FAMILIES], rotation=12, fontsize=8)
    ax.set_ylabel("regret after 100 trials"); ax.set_title("Regret by scenario type (average over severities)", fontsize=10)
    ax.legend(fontsize=7); fig.tight_layout(); fig.savefig(f4, dpi=150); plt.close(fig); paths["f4"] = f4
    return paths



M2_TXT = {  # extra columns copied from Member 2's report, table in section 5 (regret re-judged by us)
    "Bayesian optimisation": (0.781, 41.4, 0.09, 0.24, "0"), "Genetic algorithm": (0.776, 41.8, 0.11, 0.22, "25.3"),
    "Random search": (0.761, 44.0, 0.12, 0.25, "0")}


def facts(world, d, tl, src, params, seeds):
    """every number used in the written reports, in one place"""
    S, B, C, Rb, rec = d["S"], d["B"], d["C"], d["Rb"], d["rec"]
    f = {"S": S, "bs": d["bsum"], "m2": d["m2reg"], "tl": tl, "src": src, "params": params, "seeds": seeds}
    f["B_at"] = {m: {t: float(B[m]["reg"].mean(0)[int(np.argmax(B[m]["ck"] >= t))]) for t in (360, 720, 1080, 1800)} for m in B}
    f["B_fail"] = {m: (float(1 - B[m]["stream"][..., 0].mean()), float(B[m]["stream"][..., 1].mean())) for m in B}
    f["B_succ"] = {}
    for m in B:
        fin = B[m]["final"]
        f["B_succ"][m] = float(np.mean([[world.T["recovered"][a, i] for a, i in zip(row, range(world.n))] for row in fin]))
    f["C_fam"] = {m: C[m].mean(axis=1) for m in C_METHODS}
    f["C_mean"] = {m: float(C[m].mean()) for m in C_METHODS}
    f["hard"] = rec[rec.consider_other_action][["scenario", "severity"]].values.tolist()
    return f


def sev_tag(r):
    return f"{r.scenario.replace('_', ' ')} {r.severity}"


# ------------------------------------------------------------------ PDF
def build_pdf(world, d, f, paths, out_pdf):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether
    from reportlab.lib.utils import ImageReader
    S, bs, rec = f["S"], f["bs"], d["rec"]
    body = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=7)
    small = ParagraphStyle("s", parent=body, fontSize=8.5, leading=11.5, textColor=colors.HexColor("#444444"))
    cell = ParagraphStyle("c", parent=body, fontSize=8.2, leading=10.5, spaceAfter=0)
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, spaceAfter=3)
    sub = ParagraphStyle("sub", parent=body, textColor=colors.HexColor("#444444"), spaceAfter=12)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=11, spaceAfter=5, keepWithNext=1)
    bul = ParagraphStyle("bul", parent=body, leftIndent=14, bulletIndent=3, spaceAfter=3)

    def P(t, s=body): return Paragraph(t, s)
    def bullets(items): return [Paragraph(t, bul, bulletText="\u2022") for t in items]

    def numt(rows, widths, size=8.3):
        t = Table(rows, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), size),
                               ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                               ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                               ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
        return t

    def textt(rows, widths):
        w = [[Paragraph(f"<b>{c}</b>" if i == 0 else str(c), cell) for c in r] for i, r in enumerate(rows)]
        t = Table(w, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
                               ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black), ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        return t

    def pic(p, w=6.9):
        iw, ih = ImageReader(p).getSize()
        return Image(p, width=w * inch, height=w * inch * ih / iw)

    A = ["eps", "ucb", "ts", "q"]
    st = []
    bsE, bsU = S["eps"], S["ucb"]
    st += [P("Choosing remediation settings by learning from outcomes", h1),
           P("Member 1. Contextual bandits and Q-learning, compared with the formula rule and with Member 2's searches. "
             "All results are simulated.", sub),
           P("In simple words", h2),
           P("The RCA step says what is wrong; Member 2 searches freely for the best settings. This part asks a different "
             "question: if the system may only choose from a short menu of pre-approved settings, can it learn by trial and error "
             "which one to use? The menu has 36 settings (how tightly to cap the stressed resources, how much priority to give normal "
             "work, how many workers) plus one 'do nothing and escalate' entry. A <b>bandit</b> tries a menu entry, sees the score, and "
             "gradually favours the better ones. <b>Q-learning</b> instead starts from a mild setting and learns which small change "
             "(tighter cap, more priority, more workers) to make next."),
           P(f"We had no real server. As in Member 2's part, the stress levels come from the project dataset and a small simulator "
             f"decides what a setting does, so every number is a simulated result. With 100 trials per problem and 20 random seeds, "
             f"the best learner was the epsilon-greedy bandit with a regret of {bsE['regret']:.3f} (lower is better; regret is the "
             f"distance from the best settings Member 2 could find). UCB1 reached {bsU['regret']:.3f}, Thompson sampling "
             f"{S['ts']['regret']:.3f} and Q-learning {S['q']['regret']:.3f}. The formula rule scored {bs['formula']['regret']:.3f} and "
             f"Member 2's best search (Bayesian optimisation) {f['m2']['Bayesian optimisation'][100]:.3f} on the same yardstick. "
             f"The 'simple cap to 50%' rule recovered the system in only {pc(bs['rule']['success'])} of simulated trials, against "
             f"{pc(bsE['success'])} for the epsilon-greedy bandit."),
           P(f"<b>How much of this is learning, and how much is the menu?</b> The menu itself does most of the work. Choosing a menu entry at "
             f"random gives a regret of {d['random_arm']:.3f}; the single best menu entry in hindsight gives {d['best_single']:.3f}; "
             f"the best entry for each problem in hindsight gives {d['best_arm']:.3f}. The menu is built around the same idea as the "
             f"formula rule (cap a stressed resource so its stress lands below the recovery level), which this simulator favours. "
             f"So the result says that learning can pick a good entry from a sensible menu within 100 trials; it does not say that "
             f"bandits beat Bayesian optimisation in general. The two use different search spaces."),
           P("1. What this part does", h2),
           P("It sits after RCA and action selection, next to Member 2's tuner. Input: the RCA record (which resources are stressed and how "
             "badly). Output: one entry from the approved menu, which Member 3's validator checks and the approval step releases. "
             "We do not detect anomalies or find causes here."),
           P("2. Design", h2),
           P("<b>Context</b> (what the agent knows about the incident): the four stress levels (CPU, memory, disk, network, each 0 to 1) from "
             "the RCA output, and from them the worst level, how many resources are stressed, and a coarse bucket for the Q-learning table. "
             "<b>Actions</b>: the 36-entry menu is the product of three choices: cap target (the stressed resource is capped so that its stress "
             "lands at 0.3, 0.5, 0.7 or 0.9 of the recovery level), priority (0.1, 0.4 or 0.7) and workers (2, 4 or 8). Entry 36 applies "
             "nothing and escalates. Every entry stays inside Member 3's safe range; caps that would fall below 10% are put back to 10% and counted. "
             "<b>Reward</b>: minus the same score Member 2 uses (0.30 recovery time + 0.25 latency + 0.20 resource cost + 0.25 collateral cost, "
             "plus a large penalty if recovery fails), so success, time, resource cost, side effects and failures are all inside the reward. "
             "For Q-learning the reward of a move is the drop in score it caused, so the total reward over an episode is the total improvement."),
           P("<b>Exploration and exploitation.</b> UCB1 adds a bonus to rarely tried entries; Thompson sampling draws each entry's value from "
             "a belief that narrows with evidence; epsilon-greedy tries a random entry a small share of the time; LinUCB and linear Thompson "
             "sampling also use the context. Q-learning explores with a decaying random-move rate (episodes of up to 8 moves). "
             "<b>Unsafe actions.</b> The 'safety filter' variants remove, before any selection, every entry whose caps would take memory below 45% "
             "or CPU below 18% (the simulator's kill and starve zones). Where nothing safe is left, the only choice is 'do nothing and escalate'."),
           P("Settings of the learners (chosen on separate seeds, see section 8):", small)]
    pr = f["params"]
    st.append(textt([["Method", "Settings", "Method", "Settings"],
                     ["UCB1", f"bonus weight {pr['ucb']['c']}", "Thompson sampling", f"noise level {pr['ts']['s']}, prior mean 0"],
                     ["Epsilon-greedy", f"epsilon {pr['eps']['eps']}, optimistic start", "Q-learning", f"alpha {pr['q']['alpha']}, gamma 0.95, epsilon from 1.0 to 0.1, decay {pr['q']['decay']}"],
                     ["LinUCB", f"alpha {pr['linucb']['alpha']}, ridge {pr['linucb']['lam']}", "Linear Thompson", f"scale {pr['lints']['v']}, ridge {pr['lints']['lam']}"]],
                    [1.1 * inch, 2.35 * inch, 1.2 * inch, 2.35 * inch]))
    st += [P("3. What was compared", h2),
           P("The same 18 scenarios, noise, score and 'recovered' rule as Member 2, and the same yardstick: a recommended action is judged on "
             "64 fixed random draws and compared with the reference score from Member 2's large search (their recommended_settings.csv; we "
             "re-computed it and got the same values). Three experiments:"),
           ] + bullets([
        "<b>A. One problem at a time</b> (as in Member 2's study): each learner gets 100 trials on one scenario, 20 seeds. The recommended "
        "action is what the learner would pick now (not the best trial seen, which is partly luck).",
        "<b>B. One shared agent</b>: a stream of 1,800 incidents drawn from all 18 scenarios (the same total number of trials), 20 seeds. "
        "This is where the context can help, because what is learned on one incident informs the next.",
        "<b>C. A new type of problem</b>: train a shared agent on five of the six problem types (1,500 incidents) and judge it, with zero trials, "
        "on the sixth. 10 seeds."])
    st += [P("4. Results: one problem at a time (experiment A)", h2),
           P("Average over the 18 scenarios and 20 seeds after 100 trials (simulated). The last three rows are copied from Member 2's report; "
             "their regret column is re-judged by us from their trial log and matches their report within rounding.", small)]
    rows = [["Method", "Regret", "Recovered", "Time (s)", "Resource", "Collateral", "Clipped tries", "Near-best entry"]]
    for k in ["none", "rule", "formula"]:
        b = bs[k]; rows.append([LAB[k], f"{b['regret']:.3f}", pc(b["success"]), f"{b['mttr']:.1f}", f"{b['rc']:.2f}", f"{b['coll']:.2f}", "0", "-"])
    for m in A:
        s = S[m]; rows.append([LAB[m], f"{s['regret']:.3f}", pc(s["success"]), f"{s['mttr']:.1f}", f"{s['rc']:.2f}", f"{s['coll']:.2f}", f"{s['clipped']:.1f}", pc(s["near_best_arm"], 0)])
    for k, v in M2_TXT.items():
        rows.append([k + " (Member 2)", f"{f['m2'][k][100]:.3f}", pc(v[0]), f"{v[1]:.1f}", f"{v[2]:.2f}", f"{v[3]:.2f}", v[4], "-"])
    st.append(numt(rows, [2.05 * inch, .6 * inch, .72 * inch, .62 * inch, .66 * inch, .72 * inch, .78 * inch, .85 * inch], 8))
    st += [P("Clipped tries counts how often a tried setting was put back inside the safe range. 'Near-best entry' is the share of final "
             "recommendations within 0.05 of the best entry on the menu for that scenario. Executed safety violations are zero for every "
             "method: every applied setting was re-checked and none was outside its safe range.", small), Spacer(1, 4)]
    st.append(pic(paths["f1"]))
    st += [P("Rollback and failure rate. The first two columns are for the final recommended action; the last two count every trial the "
             "search made on the way (a failed trial is a fix that would have to be undone).", body)]
    rows = [["Method", "Rollback rate", "of which crashed", "Failed trials in search", "Crashed in search"]]
    rows.append([LAB["formula"], pc(1 - bs["formula"]["success"]), pc(bs["formula"]["crash"]), "no search", "no search"])
    for m in ["eps", "ucb", "ts", "q", "ucb_safe", "q_safe"]:
        s = S[m]; rows.append([LAB[m], pc(s["rollback"]), pc(s["crash"]), pc(s["search_fail"]), pc(s["search_crash"])])
    st.append(numt(rows, [2.3 * inch, 1.0 * inch, 1.2 * inch, 1.5 * inch, 1.2 * inch]))
    sf, qs = S["ucb_safe"], S["q_safe"]
    st += [P(f"The bandits waste fewer trials than Member 2's searches (about {pc(S['eps']['search_fail'], 0)} of trials failed, against 35% to 76% there), "
             f"because the menu contains many reasonable entries. The safety filter does what it is meant to: with it, the search crashes "
             f"{pc(sf['search_crash'])} of the time instead of {pc(S['ucb']['search_crash'])}. The price is large: in four problems "
             f"(memory pressure medium and high, multi resource medium and high) every capping entry risks killing the service in this simulator, "
             f"so the filtered agent escalates and the system stays unrecovered. Its regret is {sf['regret']:.3f} against {S['ucb']['regret']:.3f} "
             f"without the filter. Whether those caps are really unsafe is a simulator assumption that must be checked on a real system.", body)]
    mk = [20, 40, 60, 100]
    rows = [["Method", "20 trials", "40 trials", "60 trials", "100 trials"]]
    for m in A:
        rows.append([LAB[m]] + [f"{S[m]['regret_at'][t]:.3f}" for t in mk])
    for k in ["Bayesian optimisation", "Genetic algorithm", "Random search"]:
        rows.append([k + " (Member 2)"] + [f"{f['m2'][k][t]:.3f}" for t in mk])
    st += [P("How quickly each method gets there. Average regret after different numbers of trials:", body)]
    st.append(numt(rows, [2.5 * inch, 1 * inch, 1 * inch, 1 * inch, 1 * inch]))
    tests = {(a, b, t): (dd, p) for a, b, t, dd, p in d["tests"]}
    def tx(a, b, t):
        dd, p = tests[(a, b, t)]; return f"{abs(dd):.3f} lower (p {'' if p < 1e-4 else '= '}{ps(p)})" if dd < 0 else f"{dd:.3f} higher (p {'' if p < 1e-4 else '= '}{ps(p)})"
    st += [P(f"Paired Wilcoxon tests across the 18 scenarios against Member 2's Bayesian optimisation, which was their best search: epsilon-greedy has "
             f"regret {tx('eps', 'Bayesian optimisation', 30)} at 30 trials and {tx('eps', 'Bayesian optimisation', 100)} at 100; UCB1 {tx('ucb', 'Bayesian optimisation', 100)} "
             f"at 100; Q-learning {tx('q', 'Bayesian optimisation', 100)} at 100. These tests compare the learners with Member 2's methods on the same scenarios and the same yardstick, "
             f"but not with the same search space or the same way of choosing the recommendation, and they say nothing about how real the simulator is.", body)]
    st.append(pic(paths["f4"]))
    fam_ = world.scen["scenario"].values
    fb = bs["formula"]["by_scen"]
    fr = lambda k, nm: float((fb if k == "formula" else S[k]["regret_by_scen"])[fam_ == nm].mean())
    st += [P(f"Where each approach wins. The formula rule is clearly better than every learner only on memory pressure ({fr('formula', 'memory_pressure'):.3f} against "
             f"{fr('eps', 'memory_pressure'):.3f} for the best bandit). The learners are clearly better on CPU saturation ({fr('formula', 'cpu_saturation'):.3f} against "
             f"{fr('eps', 'cpu_saturation'):.3f}) and bursty CPU ({fr('formula', 'cpu_bursts'):.3f} against {fr('eps', 'cpu_bursts'):.3f}), and the bandits (not Q-learning) are better on "
             f"multi resource ({fr('formula', 'multi_resource'):.3f} against {fr('ucb', 'multi_resource'):.3f} for UCB1). On disk and network problems everything is close to zero. "
             "A likely reason for the CPU cases, which we have not tested separately: the formula leaves no margin for noise or for the CPU used by extra workers, and the menu "
             "has several margin and priority levels. For memory pressure the learners lose trials to entries that kill the service. "
             "Q-learning is the weakest learner: with only 100 noisy trials per problem, one-move-at-a-time learning gives a poor signal.", body),
           P("5. Results: one shared agent (experiment B)", h2)]
    B_at = f["B_at"]
    cks = sorted(B_at["linucb"])
    rows = [["Method"] + [str(c) for c in cks] + ["Recovered", "Failed"]]
    for m in B_METHODS:
        rows.append([LAB[m]] + [f"{B_at[m][c]:.3f}" for c in cks] + [pc(f["B_succ"][m]), pc(f["B_fail"][m][0])])
    st.append(P("Average regret after 360, 720, 1,080 and 1,800 incidents (columns). 'Recovered' is for the final policy; 'Failed' is the share of trials during the stream that failed.", small))
    st.append(numt(rows, [2.5 * inch, .7 * inch, .7 * inch, .7 * inch, .7 * inch, .75 * inch, .75 * inch], 8))
    bt = d["B_tests"]
    dl, pl = bt[("linucb", "ucb_pooled")]
    st += [Spacer(1, 4), pic(paths["f2"], 5.6),
           P(f"Context helps a little when the agent has seen the problem types: after 1,800 incidents LinUCB's regret is {abs(dl):.3f} lower than the shared "
             f"context-free UCB1 ({B_at['linucb'][1800]:.3f} against {B_at['ucb_pooled'][1800]:.3f}; paired Wilcoxon across the 20 seeds p {'' if pl < 1e-4 else '= '}{ps(pl)}). LinUCB and linear Thompson "
             f"sampling are about equal. Both are still above the best entry per problem in hindsight ({d['best_arm']:.3f}), and are only a little better than the "
             f"one-problem-at-a-time epsilon-greedy bandit at the same total number of trials ({S['eps']['regret']:.3f}), so sharing information saves little here. The tabular Q-learning agent is slower and "
             f"worse ({B_at['q_pooled'][1800]:.3f}) because its table has {NB * 36 * NM:,} cells. (Q-learning is read at the end of the episode that crosses each mark.)", body),
           P("6. Results: a new type of problem (experiment C)", h2)]
    fam = f["C_fam"]
    rows = [["Held-out type", "Formula rule"] + [LAB[m].split(" (")[0] for m in C_METHODS]]
    for j, nm in enumerate(FAMILIES):
        rows.append([nm.replace("_", " "), f"{d['C_formula'][j]:.3f}"] + [f"{fam[m][j]:.3f}" for m in C_METHODS])
    rows.append(["average", f"{np.mean(d['C_formula']):.3f}"] + [f"{f['C_mean'][m]:.3f}" for m in C_METHODS])
    st.append(textt([[str(c) for c in r] for r in rows], [1.3 * inch, .8 * inch, 1.25 * inch, 1.4 * inch, 1.3 * inch, 1.3 * inch]))
    best_c = min(C_METHODS, key=lambda m: f["C_mean"][m])
    st += [Spacer(1, 4), pic(paths["f3"], 5.6),
           P(f"With zero trials on the new type, the best shared learner ({LAB[best_c].split(' (')[0]}, regret {f['C_mean'][best_c]:.3f}) beats the formula rule on average "
             f"({np.mean(d['C_formula']):.3f}) but is clearly worse than the formula rule on memory pressure and multi resource, where the right action is "
             f"unlike what was seen in training. The contextual bandits do not generalise better than the context-free one. The tabular Q-learning agent cannot generalise "
             f"at all (an unseen bucket has an empty table). So a new problem type should still get a short search or a rule-based starting point.", body),
           P("7. Does the ranking hold up?", h2),
           P("Average regret after 100 trials under three versions of the study (10 seeds each; the last two change the simulator):", small)]
    Rb = d["Rb"]
    rows = [["Setting of the study", "Formula rule", "Epsilon-greedy", "UCB1", "Thompson", "Q-learning", "Random menu entry", "Lowest"]]
    for lab, r in Rb.items():
        low = min(["eps", "ucb", "ts", "q", "formula"], key=lambda k: r[k])
        rows.append([{"main": "Main setting", "noise x2": "Noise doubled", "collateral-heavy": "Collateral-heavy weights"}[lab], f"{r['formula']:.3f}", f"{r['eps']:.3f}", f"{r['ucb']:.3f}", f"{r['ts']:.3f}", f"{r['q']:.3f}", f"{r['random_arm']:.3f}", LAB.get(low, low)])
    st.append(textt(rows, [1.5 * inch, .75 * inch, .85 * inch, .6 * inch, .75 * inch, .8 * inch, .9 * inch, 1.1 * inch]))
    st += [P("In all three, epsilon-greedy has the lowest regret and UCB1 and Thompson sampling beat the formula rule. Q-learning is close to the formula rule "
             "in the main setting and better in the other two. The gaps change with the noise and the weights, so the conclusion is about the order of the methods.", body),
           P("8. Recommended actions", h2),
           P("For every scenario we trained one long run of the shared LinUCB agent (3,600 incidents) and took its choice. The result was then judged on 400 fresh random "
             "draws. The same table is in recommended_actions.csv. Recov. is the share of simulated trials that recover, Sec the average recovery time, Formula the "
             "recovery share with the formula rule, Filter the recovery share when the safety filter is on (it escalates where it finds nothing safe). "
             "'Other' marks scenarios where even the learned action recovers under 80% of the time.", small)]
    rows = [["Scenario", "Sev", "CPU", "Mem", "I/O", "Net", "Wrk", "Prio", "Recov.", "Sec", "Formula", "Filter", "Other"]]
    for r in rec.itertuples():
        rows.append([r.scenario.replace("_", " "), r.severity, f"{r.cpu_cap:.2f}", f"{r.mem_cap:.2f}", f"{r.io_cap:.2f}", f"{r.net_cap:.2f}", int(r.workers),
                     f"{r.priority:.2f}", pc(r.pred_success, 0), f"{r.pred_mttr_s:.0f}", pc(r.formula_success, 0), pc(r.safe_pred_success, 0), "yes" if r.consider_other_action else ""])
    st.append(numt(rows, [1.35 * inch, .5 * inch, .4 * inch, .4 * inch, .4 * inch, .4 * inch, .38 * inch, .42 * inch, .5 * inch, .38 * inch, .55 * inch, .45 * inch, .42 * inch], 7.6))
    ms = f"{rec.pred_score.mean() - rec.reference_score.mean():.3f}"; fs = f"{rec.formula_score.mean() - rec.reference_score.mean():.3f}"
    st += [Spacer(1, 4), P(f"On these 400 fresh draws the recommended actions have an average regret of {ms}, against {fs} for the formula rule (not directly comparable with section 4). "
                           f"Scenarios flagged 'Other' ({len(f['hard'])}: " + ", ".join(f"{a.replace('_', ' ')} {b}" for a, b in f["hard"]) +
                           "): the caps needed are so tight that they risk killing the service, so action selection should consider a different action, such as a restart. "
                           "Member 2 reached the same conclusion for these cases. The threshold behind it is a simulator assumption.", body),
           P("9. What this does and does not show", h2)] + bullets([
        "It shows how learners behave on a problem with this shape: a short menu of bounded settings, a noisy score, and a narrow region where the system recovers.",
        "It does not show that these settings would fix a real server. The simulator, the 0.30 recovery level, the kill and starve zones and the score weights are assumptions that the team should agree.",
        "The menu is built around the cap-to-a-share idea that the simulator rewards. The formula rule has the same advantage. On a real system that relationship must be measured.",
        "The recommended action is the learner's own pick, not the best trial seen as in Member 2's study, so the two sets of regrets use different recommendation rules as well as different search spaces.",
        "The stress levels were read from Member 2's recommended_settings.csv (rounded to three decimals), not recomputed from the dataset; run the script with the dataset path to recompute. This changed regret values by at most 0.003 when checked on Member 2's own methods.",
        "Rollback is counted, not acted out. Retry settings and alert thresholds were not tuned. The hyperparameters were chosen on separate seeds from a small grid; the UCB1, Thompson and epsilon-greedy values sit at the edge of their grids, so a wider grid could do slightly better.",
        "Next steps: agree the menu and safe ranges with Member 3; plug the learners into Member 3's approval step; replace the simulator with real before and after measurements where a test machine allows it."])
    st += [P("Reproducibility", h2),
           P(f"Everything comes from member1_rl_bandits.py, which imports Member 2's simulator (member2_config_optimizer.py, unchanged) and writes this report, "
             f"recommended_actions.csv, action_catalogue.csv, learning_curves.csv and trial_log.csv (seeds 0 to 4 of experiment A, {f['tl']['rows']:,} rows; "
             f"{f['tl']['outside']} outside the safe range, {f['tl']['clipped']:,} clipped before being applied; use --full-log for all 20 seeds). Scenario source: {f['src']}. "
             f"Python seeds: experiment A seed = 1000 x scenario + run number, B = 7000 + run, C = 9000 + 31 x fold + run, tuning 500000+.", small)]

    def foot(c, doc):
        c.setFont("Helvetica", 8); c.drawCentredString(letter[0] / 2, 0.45 * inch, str(doc.page))
    SimpleDocTemplate(out_pdf, pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch, topMargin=0.75 * inch, bottomMargin=0.75 * inch,
                      title="Member 1 - Q-learning and contextual bandits for remediation settings").build(st, onFirstPage=foot, onLaterPages=foot)




def mdt(rows):
    out = ["| " + " | ".join(str(c) for c in rows[0]) + " |", "|" + "|".join(["---"] * len(rows[0])) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows[1:]]
    return "\n".join(out)


def build_md(world, d, f, out_md, today):
    S, bs, rec, pr = f["S"], f["bs"], d["rec"], f["params"]
    A = ["eps", "ucb", "ts", "q"]
    L = []
    L.append("# Q-learning and Contextual Multi-Armed Bandits for Remediation Settings\n")
    L.append("**Owner:** Avichal Khanna (Member 1, optimization workstream)  \n"
             "**Status:** implemented and run in a simulator. All results are **simulated**; no real-system recovery is claimed.  \n"
             f"**Last updated:** {today}\n")
    L.append("## 1. Objective\n")
    L.append("Given a structured RCA record (which resources are stressed and how badly), choose a remediation action from a restricted, pre-approved "
             "catalogue and learn from the outcome which entry works best. Two families of method were implemented as assigned:\n\n"
             "- **Contextual and non-contextual multi-armed bandits** (UCB1, Thompson sampling, epsilon-greedy, LinUCB, linear Thompson sampling), "
             "which pick one catalogue entry per incident.\n"
             "- **Tabular Q-learning**, which starts from a mild setting and learns which small adjustment to make next.\n\n"
             "This stage is downstream of RCA and is not an anomaly detector. It complements Member 2 (continuous tuning of the settings of one action with "
             "Bayesian optimisation and a genetic algorithm) and feeds Member 3 (validator and approval gate).\n")
    L.append("## 2. Dataset and Version\n")
    L.append(f"- Input: the 18 scenarios (6 problem types x 3 severities) of Member 2's study. {f['src']}. The exact dataset file behind those values "
             "(Member 2 expects `ALL_MERGED_PREPROCESSED_V3.csv`) is **to be confirmed with Member 2** (evidence pending).\n"
             "- Each scenario is a stress level between 0 (healthy) and 1 (heaviest case in the data) for CPU, memory, disk and network.\n"
             "- No train/test split of telemetry is used. The simulator supplies the outcome of every action.\n"
             f"- Experiment A: 100 trials per scenario, {f['seeds']['A']} seeds. B: 1,800 incidents, {f['seeds']['B']} seeds. C: 6 hold-out folds x {f['seeds']['C']} seeds, "
             f"1,500 training incidents each. Robustness: {f['seeds']['R']} seeds. Hyperparameter tuning used separate seeds (from 500000).\n")
    L.append("## 3. Preprocessing and Feature Selection\n")
    L.append("Context for the contextual bandits: a bias term, the four stress levels, the worst stress, its square, `max(memory-0.3, 0)`, `max(cpu-0.3, 0)` and "
             "the share of resources above 0.3 (10 features). Q-learning uses a coarse bucket: which resources are above 0.3 (16 combinations) x worst stress "
             "below 0.5 / 0.5 to 0.9 / above 0.9. Elapsed-time and platform fields are not used.\n")
    L.append("## 4. Methodology\n")
    L.append("**Common workflow (guide section 5.2):**\n\n" + mdt([
        ["Step", "What this part does"],
        ["1. RCA input", "Reads the stress vector of the incident (see the example record below)."],
        ["2. Action selection", "Chooses one of 37 catalogue entries (36 capping settings + 'do nothing and escalate'); never generates free-form commands."],
        ["3. Parameter optimization", "The learner picks and refines the entry from trial outcomes."],
        ["4. Safety validation", "Every setting is clipped to the safe range (caps >= 0.10, workers 1 to 16, priority 0 to 1) and counted; an optional filter removes entries in the kill/starve zone before selection."],
        ["5. Controlled execution", "Only in Member 2's simulator."],
        ["6. Recovery verification", "Recovered = worst resource stress below 0.30 within 120 s and no crash."],
        ["7. Evaluation update", "Every trial is logged (trial_log.csv)."]]) + "\n")
    L.append("**Example RCA input (proposed schema, to be agreed with Samriddhi):**\n\n```json\n{\"anomaly_id\": \"A-0001\", \"scenario\": \"cpu_saturation\", \"severity\": \"medium\",\n"
             " \"stress\": {\"cpu\": 1.0, \"memory\": 0.094, \"disk\": 0.0, \"network\": 0.0}, \"rca_confidence\": 0.8}\n```\n\n"
             "Validation: all four stress values numeric in [0, 1]; unknown fields rejected; confidence in [0, 1].\n")
    L.append("**Action catalogue.** Entry = (cap target, priority, workers). The cap target `k` means: every resource whose stress is above `k x 0.30` is capped so that its stress lands "
             "at `k x 0.30`. `k` in {0.3, 0.5, 0.7, 0.9}; priority in {0.1, 0.4, 0.7}; workers in {2, 4, 8}. Entry 36 = no tuning, escalate. Full list: `action_catalogue.csv`.\n")
    L.append("**Reward.** Minus Member 2's score: 0.30 x recovery time + 0.25 x latency + 0.20 x resource cost + 0.25 x collateral cost, plus a large penalty if recovery fails "
             "(so remediation success, time, resource cost, side effects and failure are inside the reward). For Q-learning, a move's reward is the drop in observed score, "
             "so an episode's return is the total improvement.\n")
    L.append("**Exploration vs exploitation.** UCB1: bonus for rarely tried entries. Thompson sampling: draw each entry's value from a Gaussian belief. Epsilon-greedy: random entry with "
             "probability epsilon, optimistic start. LinUCB: upper confidence bound on a ridge regression per entry. Linear Thompson: sample the regression weights. "
             "Q-learning: epsilon-greedy over moves with decaying epsilon; episodes of at most 8 moves from the mildest setting. "
             "**Unsafe actions** are excluded before selection in the '+ safety filter' variants (memory cap < 0.45 or CPU cap < 0.18; both thresholds are simulator assumptions).\n")
    L.append("## 5. Model Configuration / Hyperparameters\n")
    L.append(mdt([["Method", "Settings"],
                  ["UCB1", f"bonus weight {pr['ucb']['c']} (rewards in score units)"],
                  ["Thompson sampling", f"noise level {pr['ts']['s']}, prior mean 0, one pseudo-observation"],
                  ["Epsilon-greedy", f"epsilon {pr['eps']['eps']}, optimistic start"],
                  ["LinUCB", f"alpha {pr['linucb']['alpha']}, ridge {pr['linucb']['lam']}"],
                  ["Linear Thompson", f"scale {pr['lints']['v']}, ridge {pr['lints']['lam']}"],
                  ["Q-learning (one problem)", f"alpha {pr['q']['alpha']}, gamma 0.95, epsilon 1.0 -> 0.1, decay {pr['q']['decay']} per episode"],
                  ["Q-learning (shared)", f"alpha {pr['q_pooled']['alpha']}, gamma 0.95, epsilon 1.0 -> 0.1, decay {pr['q_pooled']['decay']} per episode"]]) +
             "\n\nChosen from small grids on separate seeds (`tune.py`; the grids and winners are in the script comments and report). UCB1, Thompson and epsilon-greedy winners sit at the edge of their grids.\n")
    L.append("## 6. Evaluation Protocol and Thresholds\n")
    L.append("- Simulator, scenarios, noise, score and recovery rule are Member 2's, unchanged (`member2_config_optimizer.py`). Recovered = worst stress < 0.30 and no crash; failure after 120 s.\n"
             "- **Regret** = score of the recommended action minus the reference score of Member 2's large differential-evolution search; the recommended action is judged on 64 fixed random draws "
             "(the same draws as Member 2). Lower is better.\n"
             "- The recommended action is the learner's current choice (best estimated entry; greedy rollout for Q-learning), **not** the best trial seen as in Member 2's study.\n"
             "- A: one scenario at a time, 100 trials. B: shared agent, stream of 1,800 incidents. C: shared agent trained on five problem types, judged on the sixth with zero trials.\n"
             "- Sanity check: re-judging Member 2's `trial_log.csv` with this code reproduces their regrets (Bayesian optimisation 0.178, genetic algorithm 0.185, formula rule 0.126; random search 0.218 against 0.216).\n")
    L.append("## 7. Results\n")
    L.append("### 7.1 One problem at a time (experiment A, 18 scenarios x 20 seeds, 100 trials)\n")
    rows = [["Method", "Regret", "Recovered", "Time (s)", "Resource", "Collateral", "Clipped tries", "Near-best entry"]]
    for k in ["none", "rule", "formula"]:
        b = bs[k]; rows.append([LAB[k], f"{b['regret']:.3f}", pc(b["success"]), f"{b['mttr']:.1f}", f"{b['rc']:.2f}", f"{b['coll']:.2f}", "0", "-"])
    for m in A + ["ucb_safe", "q_safe"]:
        s = S[m]; rows.append([LAB[m], f"{s['regret']:.3f}", pc(s["success"]), f"{s['mttr']:.1f}", f"{s['rc']:.2f}", f"{s['coll']:.2f}", f"{s['clipped']:.1f}", pc(s["near_best_arm"], 0)])
    for k, v in M2_TXT.items():
        rows.append([k + " (Member 2, copied from their report; regret re-judged)", f"{f['m2'][k][100]:.3f}", pc(v[0]), f"{v[1]:.1f}", f"{v[2]:.2f}", f"{v[3]:.2f}", v[4], "-"])
    L.append(mdt(rows) + "\n")
    L.append(f"References: choosing a catalogue entry at random: regret {d['random_arm']:.3f}; best single entry in hindsight: {d['best_single']:.3f}; best entry per scenario in hindsight: {d['best_arm']:.3f}.\n")
    rows = [["Method", "Rollback rate", "of which crashed", "Failed trials in search", "Crashed in search"]]
    rows.append([LAB["formula"], pc(1 - bs["formula"]["success"]), pc(bs["formula"]["crash"]), "no search", "no search"])
    for m in A + ["ucb_safe", "q_safe"]:
        s = S[m]; rows.append([LAB[m], pc(s["rollback"]), pc(s["crash"]), pc(s["search_fail"]), pc(s["search_crash"])])
    L.append("**Rollback and failure rates** (a failed or crashed fix would have to be undone):\n\n" + mdt(rows) + "\n")
    mk = [20, 40, 60, 100]
    rows = [["Method"] + [f"{t} trials" for t in mk]]
    for m in A:
        rows.append([LAB[m]] + [f"{S[m]['regret_at'][t]:.3f}" for t in mk])
    for k in ["Bayesian optimisation", "Genetic algorithm", "Random search"]:
        rows.append([k + " (Member 2)"] + [f"{f['m2'][k][t]:.3f}" for t in mk])
    L.append("**Regret after n trials:**\n\n" + mdt(rows) + "\n")
    tests = {(a, b, t): (dd, p) for a, b, t, dd, p in d["tests"]}
    rows = [["Learner vs Member 2's Bayesian optimisation", "30 trials: difference in regret (p)", "100 trials: difference in regret (p)"]]
    for m in A:
        rows.append([LAB[m]] + [f"{tests[(m, 'Bayesian optimisation', t)][0]:+.3f} ({ps(tests[(m, 'Bayesian optimisation', t)][1])})" for t in (30, 100)])
    L.append("**Paired Wilcoxon tests** across the 18 scenarios (negative = lower regret than Bayesian optimisation). They compare different search spaces and recommendation rules and say nothing about the simulator's realism:\n\n" + mdt(rows) + "\n")
    L.append("![regret and reward curves](figures/fig1_regret_reward.png)\n\n![regret by scenario type](figures/fig4_by_type.png)\n")
    L.append("### 7.2 One shared agent (experiment B, 20 seeds)\n")
    B_at = f["B_at"]; cks = sorted(B_at["linucb"])
    rows = [["Method"] + [f"{c} incidents" for c in cks] + ["Recovered (final policy)", "Failed trials in stream"]]
    for m in B_METHODS:
        rows.append([LAB[m]] + [f"{B_at[m][c]:.3f}" for c in cks] + [pc(f["B_succ"][m]), pc(f["B_fail"][m][0])])
    L.append(mdt(rows) + "\n")
    bt = d["B_tests"]; dl, pl = bt[("linucb", "ucb_pooled")]
    L.append(f"LinUCB vs shared UCB1 without context at 1,800 incidents: difference {dl:+.3f}, paired Wilcoxon over seeds p = {ps(pl)}.\n\n![shared agent](figures/fig2_shared_agent.png)\n")
    L.append("### 7.3 New problem type (experiment C, 10 seeds)\n")
    fam = f["C_fam"]
    rows = [["Held-out type", "Formula rule"] + [LAB[m] for m in C_METHODS]]
    for j, nm in enumerate(FAMILIES):
        rows.append([nm.replace("_", " "), f"{d['C_formula'][j]:.3f}"] + [f"{fam[m][j]:.3f}" for m in C_METHODS])
    rows.append(["average", f"{np.mean(d['C_formula']):.3f}"] + [f"{f['C_mean'][m]:.3f}" for m in C_METHODS])
    L.append(mdt(rows) + "\n\n![held-out types](figures/fig3_new_type.png)\n")
    L.append("### 7.4 Robustness (10 seeds, regret after 100 trials)\n")
    Rb = d["Rb"]
    rows = [["Study", "Formula rule", "Epsilon-greedy", "UCB1", "Thompson", "Q-learning", "Random entry", "Best entry (hindsight)"]]
    for lab, r in Rb.items():
        rows.append([lab, f"{r['formula']:.3f}", f"{r['eps']:.3f}", f"{r['ucb']:.3f}", f"{r['ts']:.3f}", f"{r['q']:.3f}", f"{r['random_arm']:.3f}", f"{r['best_arm_hindsight']:.3f}"])
    L.append(mdt(rows) + "\n")
    L.append("### 7.5 Recommended actions (`recommended_actions.csv`)\n")
    L.append("One 3,600-incident run of the shared LinUCB agent per scenario set, judged on 400 fresh draws. 'Filter' = recovery share with the safety filter on.\n")
    rows = [["Scenario", "Sev", "CPU", "Mem", "I/O", "Net", "Wrk", "Prio", "Recov.", "Sec", "Formula", "Filter", "Consider other action"]]
    for r in rec.itertuples():
        rows.append([r.scenario.replace("_", " "), r.severity, f"{r.cpu_cap:.2f}", f"{r.mem_cap:.2f}", f"{r.io_cap:.2f}", f"{r.net_cap:.2f}", int(r.workers), f"{r.priority:.2f}",
                     pc(r.pred_success, 0), f"{r.pred_mttr_s:.0f}", pc(r.formula_success, 0), pc(r.safe_pred_success, 0), "yes" if r.consider_other_action else ""])
    L.append(mdt(rows) + "\n")
    L.append("### 7.6 Shared evaluation framework (guide section 5.4)\n")
    sE = S["eps"]
    L.append(mdt([["Metric", "Where reported (simulated)"],
                  ["Remediation success rate", f"Recovered column. Epsilon-greedy {pc(sE['success'])}, formula rule {pc(bs['formula']['success'])}."],
                  ["MTTR", f"Time column. Epsilon-greedy {sE['mttr']:.1f} s, formula rule {bs['formula']['mttr']:.1f} s (a failed fix counts as 120 s)."],
                  ["Resource consumption", "Resource column (average resource cost, 0 to 1.2 scale)."],
                  ["Objective improvement", f"Regret column and score; lower is better. No action: {bs['none']['regret']:.3f}."],
                  ["Safety violation rate", f"0 executed violations. {f['tl']['clipped']:,} of {f['tl']['rows']:,} logged trials were clipped back into range before being applied; {f['tl']['outside']} were outside it."],
                  ["Action selection quality", f"'Near-best entry': share of final choices within 0.05 of the best catalogue entry. Epsilon-greedy {pc(sE['near_best_arm'], 0)}, UCB1 {pc(S['ucb']['near_best_arm'], 0)}."],
                  ["Rollback / failure rate", "Rollback table above (final action and during search)."]]) + "\n")
    L.append("## 8. Observations and Interpretation\n")
    L.append(f"- Learning a choice from a short menu works within 100 trials: epsilon-greedy reaches regret {sE['regret']:.3f}, against {d['random_arm']:.3f} for a random entry. "
             f"The menu itself explains most of the gain over Member 2's searches: even the best single entry in hindsight has regret {d['best_single']:.3f}. "
             "The menu shares the cap-to-a-share idea that the simulator rewards, so it is not evidence that bandits beat Bayesian optimisation in general.\n"
             "- Epsilon-greedy and UCB1 were best at 100 trials; Thompson sampling slightly worse; Q-learning the weakest (noisy one-move-at-a-time signal, small budget).\n"
             f"- The safety filter removes crashes during search ({pc(S['ucb_safe']['search_crash'])} vs {pc(S['ucb']['search_crash'])} for UCB1) but forces escalation in "
             f"{len(f['hard'])} scenarios (memory pressure medium/high, multi resource medium/high) where every capping entry risks killing the service, which raises regret to {S['ucb_safe']['regret']:.3f}.\n"
             f"- Context helps slightly in experiment B (LinUCB {B_at['linucb'][1800]:.3f} vs {B_at['ucb_pooled'][1800]:.3f} without context) but not on unseen problem types (experiment C).\n"
             "- What the results do not prove: that any of these settings would recover a real server, or that bandits or Q-learning would beat Bayesian optimisation or a genetic algorithm in a fair continuous-space contest.\n")
    L.append("## 9. Limitations and Threats to Validity\n")
    L.append("- All outcomes come from Member 2's simulator; its formulas, the 0.30 recovery level, the kill and starve zones and the score weights are assumptions.\n"
             "- The catalogue is built around proportional caps, which the simulator favours (as it does for the formula rule). It was chosen by checking how close the best entry comes to the continuous optimum (regret 0.018), which uses simulator knowledge.\n"
             "- The recommendation rule differs from Member 2's (own pick vs best trial seen), and the search spaces differ, so the comparison with their methods is indicative.\n"
             "- Stress levels were read from `recommended_settings.csv` (3 decimals), not recomputed from the dataset.\n"
             "- Hyperparameters were tuned on separate seeds from small grids and are at grid edges for three methods. Experiment C and the robustness runs use 10 seeds.\n"
             "- Rollback is counted, not acted out; retry settings and alert thresholds were not tuned; tabular Q-learning cannot generalise to unseen context buckets.\n")
    L.append("## 10. Reproducibility\n")
    L.append("- Script: `member1_rl_bandits.py` (imports Member 2's `member2_config_optimizer.py`, unchanged, from the same folder).\n"
             "- Environment: Python 3, numpy, pandas, scipy, scikit-learn, matplotlib, reportlab.\n"
             "- Command: `python member1_rl_bandits.py` (uses `recommended_settings.csv` and `trial_log.csv` from Member 2 in the same folder), or `python member1_rl_bandits.py ALL_MERGED_PREPROCESSED_V3.csv` "
             "to recompute the stress levels from the dataset; `--quick` for a short run; `--full-log` to log all 20 seeds.\n"
             "- Outputs: `Member1_RL_Bandits_Report.pdf`, `recommended_actions.csv`, `action_catalogue.csv`, `learning_curves.csv`, `trial_log.csv`.\n"
             f"- Seeds: A = 1000 x scenario + run, B = 7000 + run, C = 9000 + 31 x fold + run, tuning 500000+. Trial log: {f['tl']['rows']:,} rows (seeds 0 to 4 of experiment A).\n")
    L.append("## 11. Conclusion\n")
    L.append(f"In the simulator, a bandit that chooses among 36 pre-approved settings learns a good one within 100 trials (regret {sE['regret']:.3f}, {pc(sE['success'])} recovered), "
             f"clearly better than the simple 50% rule ({pc(bs['rule']['success'])} recovered) and better than the formula rule ({bs['formula']['regret']:.3f}) on this yardstick, with far fewer failed trials during "
             "the search than random search, Bayesian optimisation or a genetic algorithm. Q-learning works but is weaker. Five of the 18 situations in Member 2's study, and four in this one, "
             "need a different action (such as a restart) rather than a cap. These conclusions hold only for the simulator.\n")
    L.append("## 12. Evidence and References\n")
    L.append("- Simulator and scenarios: `member2_config_optimizer.py`, `recommended_settings.csv`, `trial_log.csv` (Member 2).\n"
             "- This work: `member1_rl_bandits.py`, `Member1_RL_Bandits_Report.pdf`, CSV outputs above.\n"
             "- Status per team guide: implemented in a simulator; real-system validation pending.\n")
    open(out_md, "w").write("\n".join(L))




# ================================================================== run everything
TUNED = {"ucb": {"c": 0.03}, "ts": {"s": 0.05}, "eps": {"eps": 0.05}, "q": {"alpha": 0.1, "decay": 0.9},
         "linucb": {"alpha": 0.3, "lam": 10.0}, "lints": {"v": 0.1, "lam": 10.0}, "q_pooled": {"alpha": 0.3, "decay": 0.97}}
# found by tune_hyperparameters.py on seeds 500000+ (separate from the seeds of the study)


def cached(cache, name, fn):
    if cache:
        os.makedirs(cache, exist_ok=True)
        p = os.path.join(cache, f"stage_{name}.pkl")
        if os.path.exists(p):
            print(f"  [{name}] loaded from cache", flush=True)
            return pickle.load(open(p, "rb"))
    out = fn()
    if cache:
        pickle.dump(out, open(p, "wb"))
    return out


def main():
    import argparse, datetime, shutil, tempfile
    ap = argparse.ArgumentParser(description="Member 1: Q-learning and contextual bandits for remediation settings")
    ap.add_argument("dataset", nargs="?", default=None, help="optional: ALL_MERGED_PREPROCESSED_V3.csv (otherwise stress levels are read from recommended_settings.csv)")
    ap.add_argument("--recommended", default="recommended_settings.csv")
    ap.add_argument("--member2-log", default="trial_log.csv")
    ap.add_argument("--out", default=".")
    ap.add_argument("--quick", action="store_true", help="few seeds, runs in about a minute")
    ap.add_argument("--full-log", action="store_true", help="write all 20 seeds of experiment A to trial_log_member1.csv")
    ap.add_argument("--cache", default=None, help="folder to keep finished stages, so an interrupted run can resume")
    a = ap.parse_args()
    seeds = {"A": 3, "B": 3, "C": 2, "R": 2} if a.quick else {"A": 20, "B": 20, "C": 10, "R": 10}
    os.makedirs(a.out, exist_ok=True)
    scen, src = load_scen(a.dataset, a.recommended)
    print("building scenarios and reference scores ...", flush=True)
    world = World(scen)
    params = TUNED
    print("experiment A (one problem at a time) ...", flush=True)

    def stageA():
        R = stage_A(world, params, seeds["A"], 100)
        return {"R": R, "S": {m: summarise_A(world, R[m]) for m in R}, "base": baselines(world),
                "m2": member2_from_log(world, a.member2_log)}
    A = cached(a.cache, "A", stageA)
    print("experiment B (shared agent) ...", flush=True)
    B = cached(a.cache, "B", lambda: stage_B(world, params, seeds["B"], 1800))
    print("experiment C (new problem type) ...", flush=True)
    C = cached(a.cache, "C", lambda: stage_C(world, params, seeds["C"], 100))
    print("robustness ...", flush=True)

    def stageR():
        out = {}
        wts = {"time": 0.15, "latency": 0.20, "resource": 0.15, "collateral": 0.50}
        for lab, ns, wt in [("main", 1.0, None), ("noise x2", 2.0, None), ("collateral-heavy", 1.0, wts)]:
            w2 = world if lab == "main" else World(scen, wt, ns)
            row = {}
            for m in ["ucb", "ts", "eps", "q"]:
                row[m] = summarise_A(w2, run_A_all(w2, m, params, seeds["R"], 100, seed0=20000))["regret"]
            b = baselines(w2)
            row["formula"] = float((b["formula"]["J"] - w2.jstar).mean())
            row["rule"] = float((b["rule"]["J"] - w2.jstar).mean())
            row["random_arm"] = float((w2.T["J"] - w2.jstar[None, :]).mean())
            row["best_arm_hindsight"] = float((w2.T["J"].min(0) - w2.jstar).mean())
            out[lab] = row
        return out
    Rb = cached(a.cache, "R", stageR)
    print("recommended actions ...", flush=True)
    rec = cached(a.cache, "T", lambda: recommended_table(world, params, 3600 if not a.quick else 900))
    d = collect(world, A, B, C, Rb, rec)
    # ---- files
    write_catalogue(os.path.join(a.out, "action_catalogue.csv"))
    rec.to_csv(os.path.join(a.out, "recommended_actions.csv"), index=False)
    tl = write_trial_log(world, A["R"], os.path.join(a.out, "trial_log_member1.csv"), 100 if a.full_log else min(5, seeds["A"]))
    rows = []
    for m in A["S"]:
        for t in range(100):
            rows.append(("A", LAB[m], t + 1, A["S"][m]["curve"][t], A["S"][m]["curve_ci"][t]))
    for m in B:
        mu = B[m]["reg"].mean(0); ci = 1.96 * B[m]["reg"].std(0, ddof=1) / np.sqrt(B[m]["reg"].shape[0])
        for t, x, c in zip(B[m]["ck"], mu, ci):
            rows.append(("B", LAB[m], int(t), x, c))
    pd.DataFrame(rows, columns=["experiment", "method", "trials", "regret_mean", "regret_ci95"]).round(5).to_csv(os.path.join(a.out, "learning_curves.csv"), index=False)
    f = facts(world, d, tl, src, params, seeds)
    figdir = os.path.join(a.out, "figures"); os.makedirs(figdir, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        paths = figures(world, d, tmp)
        build_pdf(world, d, f, paths, os.path.join(a.out, "Member1_RL_Bandits_Report.pdf"))
        for k, nm in [("f1", "fig1_regret_reward"), ("f2", "fig2_shared_agent"), ("f3", "fig3_new_type"), ("f4", "fig4_by_type")]:
            shutil.copy(paths[k], os.path.join(figdir, nm + ".png"))
    build_md(world, d, f, os.path.join(a.out, "avichal-rl-and-bandits.md"), datetime.date.today().isoformat())
    print("done. wrote report, markdown, CSVs and figures to", os.path.abspath(a.out))


if __name__ == "__main__":
    main()
