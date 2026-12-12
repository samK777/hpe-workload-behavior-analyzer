"""The team's anomaly detectors, made usable on live readings. Each one follows its owner's script step by step (the
scripts themselves read a CSV and write tables, so they cannot score one new reading):

  kmeans_distance : Arshita, K-Means with 10 clusters fit on the train split; a reading is unusual when it is farther from
                    its cluster centre than 95% of that cluster's training rows
  cluster_size    : Eshita, K-Means with 30 clusters after PCA; a reading is unusual when it falls into one of the small
                    clusters that hold the last 3% of the dataset
  hdbscan         : Ashish, V3.3: robust scaling, family balancing, PCA, HDBSCAN; unusual = outlier score above 97.5% of the dataset

With the dataset's own columns these functions give exactly the numbers in the owners' reports (tests/test_team.py).
Live, two kinds of columns are left out: those a live machine cannot supply (see train_models.py), and elapsed_seconds,
because a server runs for days while the recordings lasted minutes, which would make every reading look far away.
They are reported by /diagnose but raise no alarm: eval/team_detectors.py measures each one on the labelled fault tests."""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

try:
    import hdbscan
except ImportError:                      # optional: without it the other detectors still work
    hdbscan = None

FILE = "team_detectors.pkl"
SEED = 42
OWNERS = {"kmeans_distance": "K-Means distance (Arshita)", "cluster_size": "Cluster size (Eshita)", "hdbscan": "HDBSCAN V3.3 (Ashish)"}


def _clean(X, sentinel):
    return X.drop(columns="elapsed_seconds_scaled", errors="ignore").replace(sentinel, np.nan)


# ------------------------------------------------------------------ Arshita: distance to the cluster centre
def fit_kmeans_distance(X, train):
    medians = X[train].median()
    Z = X[train].fillna(medians).to_numpy()
    km = KMeans(n_clusters=10, random_state=SEED, n_init=10).fit(Z)
    own = km.transform(Z)[np.arange(len(Z)), km.labels_]
    cut = np.array([np.percentile(own[km.labels_ == c], 95) for c in range(10)])
    return {"columns": list(X.columns), "medians": medians, "model": km, "cut": cut}


def score_kmeans_distance(m, X):
    Z = X[m["columns"]].fillna(m["medians"]).to_numpy()
    c = m["model"].predict(Z)
    d, cut = m["model"].transform(Z)[np.arange(len(Z)), c], m["cut"][c]
    return d / cut, 1.0, d > cut


# ------------------------------------------------------------------ Eshita: membership of a small cluster
def fit_cluster_size(X, k=30, mass=0.97, max_rate=0.05):
    medians = X.median()
    scaler = StandardScaler().fit(X.fillna(medians).to_numpy())
    Z = scaler.transform(X.fillna(medians).to_numpy())
    pca = PCA(n_components=15, random_state=SEED).fit(Z)
    km = KMeans(n_clusters=k, n_init=20, max_iter=300, random_state=SEED).fit(pca.transform(Z))
    sizes = pd.Series(km.labels_).value_counts().sort_values(ascending=False)
    before = (sizes / len(X)).cumsum().shift(fill_value=0)
    small = sizes.index[before >= mass]
    if sizes[small].sum() / len(X) > max_rate:                     # Eshita's fallback: only the smallest fifth of the clusters
        small = sizes.index[sizes <= np.percentile(sizes.values, 20)]
    share = np.array([sizes[c] / len(X) for c in range(k)])
    return {"columns": list(X.columns), "medians": medians, "scaler": scaler, "pca": pca, "model": km,
            "small": np.array(sorted(small)), "share": share, "cut": float(share[small].max())}


def score_cluster_size(m, X):
    Z = m["pca"].transform(m["scaler"].transform(X[m["columns"]].fillna(m["medians"]).to_numpy()))
    c = m["model"].predict(Z)
    return m["share"][c], m["cut"], np.isin(c, m["small"])          # score = share of the dataset in this cluster


# ------------------------------------------------------------------ Ashish: HDBSCAN V3.3
CLIP, MIN_SCALE_RATIO = 10.0, 0.10
FAMILIES = {"CPU": ("cpu_", "load_1m"), "Network": ("network_",), "Disk": ("disk_",), "Memory": ("memory_", "swap_"), "GPU": ("gpu_",)}


def robust_scale(X):
    """median and scale per column: MAD, or IQR / 1.349, or std when the one before is under 10% of the std"""
    med, std = np.nanmedian(X, axis=0), np.nanstd(X, axis=0)
    mad = 1.4826 * np.nanmedian(np.abs(X - med), axis=0)
    q1, q3 = np.nanquantile(X, [0.25, 0.75], axis=0)
    iqr = (q3 - q1) / 1.349
    scale = np.where(mad >= MIN_SCALE_RATIO * std, mad, np.where(iqr >= MIN_SCALE_RATIO * std, iqr, std))
    return med, np.where(~np.isfinite(scale) | (scale < 1e-9), 1.0, scale)


def family(column):
    return next(f for f, starts in FAMILIES.items() if column.startswith(starts))


def _hdbscan_inputs(m, X):
    X = X[m["columns"]]
    Z = np.clip((X.fillna(m["medians"]).to_numpy() - m["med"]) / m["scale"], -CLIP, CLIP) * m["weight"]
    return np.hstack([Z, X[m["gaps"]].isna().to_numpy(float)])


def fit_hdbscan(X):
    X = X[[c for c in X.columns if c not in ("elapsed_seconds_scaled", "intensity_encoded_scaled")]]
    medians = X.median()
    med, scale = robust_scale(X.fillna(medians).to_numpy())
    fam = pd.Series([family(c) for c in X.columns])
    m = {"columns": list(X.columns), "medians": medians, "med": med, "scale": scale,
         "weight": 1 / np.sqrt(fam.map(fam.value_counts()).to_numpy()), "gaps": [c for c in X.columns if X[c].isna().any()]}
    Z = _hdbscan_inputs(m, X)
    cum = np.cumsum(PCA(n_components=min(20, Z.shape[1]), random_state=SEED).fit(Z).explained_variance_ratio_)
    m["pca"] = PCA(n_components=int(np.clip(np.searchsorted(cum, 0.95) + 1, 8, 20)), random_state=SEED).fit(Z)
    m["model"] = hdbscan.HDBSCAN(min_cluster_size=150, min_samples=30, metric="euclidean", cluster_selection_method="eom",
                                 prediction_data=True).fit(m["pca"].transform(Z))
    scores = np.nan_to_num(m["model"].outlier_scores_, nan=0.0, posinf=0.0, neginf=0.0)
    m["cut"], m["rows_flagged"] = float(np.quantile(scores, 0.975)), int((scores >= np.quantile(scores, 0.975)).sum())
    return m


def score_hdbscan(m, X):
    s = np.nan_to_num(hdbscan.approximate_predict_scores(m["model"], m["pca"].transform(_hdbscan_inputs(m, X))))
    return s, m["cut"], s >= m["cut"]


SCORERS = {"kmeans_distance": score_kmeans_distance, "cluster_size": score_cluster_size, "hdbscan": score_hdbscan}


# ------------------------------------------------------------------ all of them
def fit(X, train, sentinel):
    """X: live features of the dataset, train: True for the team's train split"""
    X = _clean(X, sentinel)
    out = {"kmeans_distance": fit_kmeans_distance(X, train), "cluster_size": fit_cluster_size(X)}
    if hdbscan:
        out["hdbscan"] = fit_hdbscan(X)
    return out


def flags(models, X, sentinel):
    """name -> (score, threshold, unusual?) for every row"""
    X = _clean(X, sentinel)
    return {k: SCORERS[k](m, X) for k, m in models.items() if k != "hdbscan" or hdbscan}


def report(models, x, sentinel):
    """the newest reading, in the shape /diagnose uses for the other detectors"""
    out = {}
    for k, (score, cut, flag) in flags(models, x, sentinel).items():
        out[k] = {"flag": bool(np.asarray(flag)[0]), "score": round(float(np.asarray(score)[0]), 4), "threshold": round(float(cut), 4)}
    return out
