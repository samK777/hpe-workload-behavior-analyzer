"""
Dendrogram based anomaly detection on the test split of ALL_MERGED_PREPROCESSED_V3.csv.

Agglomerative clustering (scipy linkage) with four linkage types. Every row starts as its
own cluster and the two closest clusters are merged until one is left. A row that only
joins a big group very late is far from everything else, so we call it an anomaly.

Score: for every row, the merge height at which it first ends up inside a cluster of at
least min_size rows (1% of the rows). The top 10% scores are flagged, same operating point
as the Isolation Forest / COPOD runs. No labels are used to build the tree. workload_type
== 'stress' is only used afterwards to get a rough ROC-AUC.

Features: 47 scaled columns (gpu columns and the two packet counters left out, reasons are
in the report).

run:   python dendrogram_anomaly_detection.py ALL_MERGED_PREPROCESSED_V3.csv
output: Dendrogram_Anomaly_Detection.pdf  (nothing else is written)
"""
import os
import sys
import tempfile

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from scipy.cluster.hierarchy import linkage, dendrogram, cophenet, fcluster
from scipy.spatial.distance import pdist
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score, adjusted_rand_score, normalized_mutual_info_score
from pyod.models.copod import COPOD

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image

args = [a for a in sys.argv[1:] if not a.startswith("--")]
path = args[0] if args else "ALL_MERGED_PREPROCESSED_V3.csv"
OUT_PDF = "Dendrogram_Anomaly_Detection.pdf"
CONTAM = 0.10

df = pd.read_csv(path, low_memory=False)
train = df[df["split"] == "train"].reset_index(drop=True)
test = df[df["split"] == "test"].reset_index(drop=True)
n = len(test)
proxy = (test["workload_type"] == "stress").astype(int).to_numpy()

# gpu columns are empty on every Mac row. a -999 filler would dominate the euclidean
# distances (all Mac rows far away from all Windows rows), so they are left out here.
scaled = [c for c in df.columns if c.endswith("_scaled")]
base_feats = [c for c in scaled if not c.startswith("gpu_percent")]
# network_packets_sent / _recv are running totals since boot: they never go down inside a
# run and start anywhere between ~30 thousand and ~100 million depending on machine and
# session, so they say more about the session than the workload.
feats = [c for c in base_feats if not c.startswith("network_packets")]


def settle_height(Z, n, min_size):
    """height at which each row first sits in a cluster with >= min_size rows"""
    score = np.full(n, np.nan)
    pending = {i: [i] for i in range(n)}   # rows not yet in a big enough cluster
    size = np.ones(2 * n - 1, dtype=int)
    for k, (a, b, h, s) in enumerate(Z):
        a, b = int(a), int(b)
        new = n + k
        size[new] = int(s)
        rows = pending.pop(a, []) + pending.pop(b, [])
        if size[new] >= min_size:
            for r in rows:
                score[r] = h
        else:
            pending[new] = rows
    return score


def top_flag(score, frac=CONTAM):
    return score >= np.quantile(score, 1 - frac)


def analyse(feats):
    X_train = train[feats].to_numpy()
    X_test = test[feats].to_numpy()
    assert not np.isnan(X_test).any() and not np.isnan(X_train).any()

    d = pdist(X_test)   # euclidean, condensed
    min_size = max(2, int(round(0.01 * n)))
    res = {"n_features": len(feats), "min_size": min_size, "linkage": {}}
    trees = {}
    for method in ["ward", "average", "complete", "single"]:
        Z = linkage(d, method=method)
        coph, _ = cophenet(Z, d)
        score = settle_height(Z, n, min_size)
        flagged = top_flag(score)
        trees[method] = (Z, score, flagged)
        res["linkage"][method] = {
            "cophenetic": float(coph),
            "auc": float(roc_auc_score(proxy, score)),
            "flagged": int(flagged.sum()),
            "flag_rate": float(flagged.mean()),
        }

    Zw, ward_score, fw = trees["ward"]
    res["ties_at_cut"] = int((ward_score == np.quantile(ward_score, 1 - CONTAM)).sum())
    res["sensitivity"] = {f: float(roc_auc_score(proxy, settle_height(Zw, n, max(2, int(round(f * n))))))
                          for f in [0.005, 0.01, 0.02, 0.05]}

    lab2 = fcluster(Zw, 2, criterion="maxclust")
    small = lab2 == pd.Series(lab2).value_counts().idxmin()
    res["split"] = {
        "small": int(small.sum()), "big": int((~small).sum()),
        "small_stress": int(((test["workload_type"] == "stress").to_numpy() & small).sum()),
        "small_bursty": int(((test["workload_type"] == "bursty").to_numpy() & small).sum()),
        "bursty_total": int((test["workload_type"] == "bursty").sum()),
        "small_mac": int(((test["machine"] == "MAC").to_numpy() & small).sum()),
        "small_win": int(((test["machine"] == "WIN").to_numpy() & small).sum()),
    }
    lab8 = fcluster(Zw, 8, criterion="maxclust")
    res["ari"] = float(adjusted_rand_score(test["workload_type"], lab8))
    res["nmi"] = float(normalized_mutual_info_score(test["workload_type"], lab8))

    # same rows, other detectors, fitted on train and scored on test
    iso = IsolationForest(n_estimators=300, random_state=42, n_jobs=-1).fit(X_train)
    iso_score = -iso.score_samples(X_test)
    cop_score = COPOD().fit(X_train).decision_function(X_test)
    for name, sc in [("iforest", iso_score), ("copod", cop_score)]:
        fl = top_flag(sc)
        res[name] = {"auc": float(roc_auc_score(proxy, sc)),
                     "flagged": int(fl.sum()), "flag_rate": float(fl.mean())}
    res["agree_iforest"] = float((fw == top_flag(iso_score)).mean())
    res["agree_copod"] = float((fw == top_flag(cop_score)).mean())
    res["overlap_iforest"] = float(top_flag(iso_score)[fw].mean())
    res["overlap_copod"] = float(top_flag(cop_score)[fw].mean())

    res["by_type"] = pd.Series(fw).groupby(test["workload_type"]).mean().sort_values(ascending=False).to_dict()
    res["by_intensity"] = pd.Series(fw).groupby(test["intensity"]).mean().to_dict()
    return res, Zw


print(f"test rows: {n}, stress rows in test: {proxy.sum()} ({100 * proxy.mean():.1f}%)")
r, Zw = analyse(feats)
for k, v in r["linkage"].items():
    print(f"  {k:9s} ROC-AUC={v['auc']:.3f}  flagged={v['flagged']} ({100 * v['flag_rate']:.2f}%)")
print(f"  iforest   ROC-AUC={r['iforest']['auc']:.3f}   copod ROC-AUC={r['copod']['auc']:.3f}")

# the single rows that stay alone in the truncated dendrogram
ivl = dendrogram(Zw, truncate_mode="lastp", p=30, no_plot=True)["ivl"]
lone = [int(x) for x in ivl if not x.startswith("(")]

with tempfile.TemporaryDirectory() as tmp:
    # ---- figures (only live inside the pdf) ----
    f1 = os.path.join(tmp, "tree.png")
    plt.figure(figsize=(11, 5.5))
    dendrogram(Zw, truncate_mode="lastp", p=30, show_leaf_counts=True,
               leaf_rotation=90, leaf_font_size=8, color_threshold=0)
    plt.title(f"Ward dendrogram of the {n:,} test rows, {r['n_features']} features (last 30 merges shown)")
    plt.xlabel("cluster (number of rows in brackets)")
    plt.ylabel("Ward merge distance")
    plt.tight_layout()
    plt.savefig(f1, dpi=150)
    plt.close()

    f2 = os.path.join(tmp, "bars.png")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.5))
    order = list(r["by_type"].keys())[::-1]
    ax[0].barh(order, [r["by_type"][k] * 100 for k in order], color="#4c78a8")
    ax[0].axvline(CONTAM * 100, color="k", ls="--", lw=1)
    ax[0].set_xlabel("% of rows flagged (Ward, top 10% rule)")
    ax[0].set_title("Flag rate by workload type")
    labels = ["Ward", "average", "complete", "single", "COPOD", "Iso. Forest"]
    aucs = [r["linkage"][m]["auc"] for m in ["ward", "average", "complete", "single"]] + \
           [r["copod"]["auc"], r["iforest"]["auc"]]
    ax[1].bar(labels, aucs, color=["#4c78a8"] * 4 + ["#9d9d9d"] * 2)
    ax[1].axhline(0.5, color="k", ls=":", lw=1)
    ax[1].set_ylim(0.4, 0.85)
    ax[1].set_ylabel("ROC-AUC vs stress proxy")
    ax[1].set_title(f"Detectors on the same {n:,} rows")
    for i, v in enumerate(aucs):
        ax[1].text(i, v + 0.005, f"{v:.3f}", ha="center", fontsize=8)
    plt.setp(ax[1].get_xticklabels(), rotation=20)
    plt.tight_layout()
    plt.savefig(f2, dpi=150)
    plt.close()

    # ---- report ----
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=7)
    small = ParagraphStyle("small", parent=body, fontSize=8.5, leading=11.5, textColor=colors.HexColor("#444444"))
    cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=12, spaceAfter=0)
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, spaceAfter=3)
    sub = ParagraphStyle("sub", parent=body, textColor=colors.HexColor("#444444"), spaceAfter=12)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=11,
                        spaceAfter=5, keepWithNext=1)
    mono = ParagraphStyle("mono", parent=body, fontName="Courier", fontSize=9.5, leading=13,
                          spaceAfter=5, keepWithNext=1)
    step = ParagraphStyle("step", parent=body, leftIndent=16, firstLineIndent=-16, spaceAfter=5)
    lead = ParagraphStyle("lead", parent=body, keepWithNext=1)

    def table(rows, widths, pad=3):
        t = Table(rows, colWidths=widths)
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
            ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad)]))
        return t

    def text_table(rows, widths):
        wrapped = [[Paragraph(f"<b>{c}</b>" if i == 0 else c, cell) for c in row] for i, row in enumerate(rows)]
        t = Table(wrapped, colWidths=widths)
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
            ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        return t

    def pic(p, width):
        w, h = ImageReader(p).getSize()
        return Image(p, width=width, height=width * h / w)

    def pct(x, dec=1):
        return f"{100 * x:.{dec}f}%"

    L, sp, s = r["linkage"], r["split"], r["sensitivity"]
    w = L["ward"]
    branch_sizes = [int(x.strip("()")) for x in ivl if x.startswith("(")]
    tiny = sum(1 for z in branch_sizes if z < 10)
    n_pairs = n * (n - 1) // 2
    expected_flags = int(round(CONTAM * n))
    story = []

    story.append(Paragraph("Dendrogram based anomaly detection", h1))
    story.append(Paragraph(f"HPE workload analyser. Test split of ALL_MERGED_PREPROCESSED_V3.csv ({n:,} rows).", sub))

    story.append(Paragraph("In simple words", h2))
    story.append(Paragraph(
        f"We took the {n:,} test rows and grouped them by how similar they are, a bit like sorting photos into "
        "piles of look-alikes. Every row starts in its own pile and we keep merging the two most similar piles "
        "until only one is left. The record of those merges is the tree, called a dendrogram. A row that stays "
        "alone, or only joins a big pile near the top of the tree, is very different from everything else, so we "
        "call it an anomaly.", body))
    story.append(Paragraph(
        f"We flagged the 10% of rows that joined latest ({w['flagged']} rows). There are no real anomaly labels, so "
        f"we checked the result in indirect ways. The main check scored {w['auc']:.2f} (0.5 is random guessing, "
        "1.0 is perfect). Isolation Forest and COPOD scored a bit higher on the same rows, so this method works "
        "but is best used next to them, not instead of them.", body))

    # ---------------- 1 ----------------
    story.append(Paragraph("1. How the anomaly detection was done", h2))
    story.append(Paragraph(
        "The method is unsupervised: it never sees the workload label. It works in five steps.", body))
    story.append(Paragraph(
        f"1.&nbsp;&nbsp;Take the {n:,} rows of the test split and the {r['n_features']} scaled feature columns "
        "(CPU, memory, swap, disk, network and load readings, plus their rolling mean, rolling std, change and "
        "range columns).", step))
    story.append(Paragraph(
        f"2.&nbsp;&nbsp;Measure how far every row is from every other row (Euclidean distance on the scaled "
        f"columns, so no single column dominates). That is {n_pairs:,} distances.", step))
    story.append(Paragraph(
        "3.&nbsp;&nbsp;Build the tree. Every row starts as its own cluster and the two closest clusters are merged, "
        "one step at a time, until one cluster is left. Ward linkage decides what closest means. Every merge "
        "gets a height, which is the distance at which it happened.", step))
    story.append(Paragraph(
        f"4.&nbsp;&nbsp;Give every row a score: the height at which the row first ends up in a cluster of at least "
        f"{r['min_size']} rows (1% of the test rows). A row that belongs to a normal group joins a big cluster "
        "early and gets a low score. A row that sits alone, or in a tiny group, only joins a big cluster high up "
        "and gets a high score.", step))
    story.append(Paragraph(
        "5.&nbsp;&nbsp;Flag the 10% of rows with the highest scores as anomalies.", step))
    story.append(Paragraph(
        "Two groups of columns were left out of the features. The gpu_percent columns are empty on every Mac "
        "row, and a filler value like -999 would dominate the distances and push all Mac rows far away from all "
        "Windows rows. network_packets_sent and network_packets_recv are running totals since boot. They never "
        "go down inside a run and start anywhere between about 29 thousand and 105 million depending on the "
        "machine and session, so they tell you more about the session than about the workload.", body))

    # ---------------- 2 ----------------
    story.append(Paragraph("2. How we checked it", h2))
    story.append(Paragraph(
        "No column says which rows are really anomalous, so we cannot calculate an accuracy. We checked the result "
        "in these ways instead.", body))
    story.append(Paragraph(
        f"<b>Stress rows as a stand-in.</b> Stress rows run CPU, memory, disk and network load at the same time, so "
        f"they should look abnormal. We did not use them to build the tree, only to score it afterwards with a "
        f"ROC-AUC. Roughly, it is the chance that a random stress row gets a higher score than a random non-stress "
        f"row. Ward gets {w['auc']:.3f}. A score of 0.5 would be random.", body))
    story.append(Paragraph(
        f"<b>Other detectors on the same rows.</b> Isolation Forest scores {r['iforest']['auc']:.3f} and COPOD "
        f"{r['copod']['auc']:.3f} (both fitted on the train split and scored on test), so Ward is a little behind "
        f"both. We also looked at how many of Ward's flagged rows the other detector flags too: "
        f"{pct(r['overlap_iforest'], 0)} for Isolation Forest and {pct(r['overlap_copod'], 0)} for COPOD, against about "
        f"10% by chance. They share some of the signal but pick quite different rows. (Plain agreement on the "
        f"flag / no flag decision is {pct(r['agree_iforest'], 0)} and {pct(r['agree_copod'], 0)}, but two unrelated "
        "detectors flagging 10% each already agree on about 82% of rows, so that figure says little.)", body))
    story.append(Paragraph(
        "<b>Does what gets flagged make sense.</b> Flag rates by workload type and intensity are in section 4. "
        "Bursty and stress rows are flagged most and low intensity rows least, which is what we would expect.", body))
    if len(lone) == 2 and (test.loc[lone, "sample_number"] <= 2).all():
        a = test.loc[lone[0]]
        story.append(Paragraph(
            f"<b>Looking at the most isolated rows.</b> The two single rows on the tree ({lone[0]} and {lone[1]}) "
            f"are the first two samples of one {'Windows' if a['machine'] == 'WIN' else 'Mac'} {a['workload_type']} run. "
            f"The first has a disk write rate of {a['disk_write_mbps']:,.0f} MB/s with {a['cpu_percent']:.0f}% CPU and a "
            f"sampling interval of {a['elapsed_seconds']:.3f} seconds, which looks like a start-up artifact of the "
            "collector and not a real workload. We have not checked the first samples of the other runs.", body))
    story.append(Paragraph(
        f"<b>Changing the settings.</b> The four linkage types give ROC-AUC values between "
        f"{min(v['auc'] for v in L.values()):.3f} and {max(v['auc'] for v in L.values()):.3f}. Changing the minimum "
        f"cluster size moves the Ward score more: {s[0.005]:.3f}, {s[0.01]:.3f}, {s[0.02]:.3f} and {s[0.05]:.3f} for "
        "0.5%, 1%, 2% and 5% of the rows. We fixed 1% before looking at any results and report that one. The 2% "
        "value is higher than Isolation Forest, but we only saw it afterwards, so we do not use it as the headline "
        "number.", body))
    story.append(Paragraph(
        "<b>Same result on every run.</b> The clustering has no random part and the two comparison detectors use a "
        "fixed seed, so running the script again gives the same numbers.", body))

    # ---------------- 3 ----------------
    story.append(Paragraph("3. Clustering methods and how the clusters formed", h2))
    story.append(Paragraph(
        "Hierarchical clustering comes in two kinds. Agglomerative works bottom-up: every row starts alone and the "
        "closest clusters are merged until one is left. Divisive works top-down: all rows start in one cluster "
        "and it is split again and again. Both give a dendrogram. The only thing that changes the result inside "
        "the agglomerative kind is how the distance between two clusters is measured, which is called the linkage.",
        body))
    story.append(text_table([
        ["Linkage", "Distance between two clusters is", "What it tends to do"],
        ["Ward", "the increase in total spread you get if the two clusters are merged",
         "compact clusters of similar size"],
        ["Average", "the average distance over all pairs of rows, one from each cluster", "somewhere in between"],
        ["Complete", "the distance between the two farthest rows", "tight clusters, sensitive to outliers"],
        ["Single", "the distance between the two closest rows",
         "long chains, can join groups through a trail of nearby rows"],
    ], [0.9 * inch, 3.1 * inch, 2.3 * inch]))
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        "The tree below is the Ward tree for our test rows. Only the last 30 merges are drawn, the number in "
        "brackets is how many rows sit under that branch. "
        f"The first split divides the rows into groups of {sp['small']:,} and {sp['big']:,}. The smaller group has "
        f"{sp['small_stress'] or 'no'} stress rows and only {sp['small_bursty']} of the {sp['bursty_total']} bursty rows, "
        f"but it holds all the other workload types and both machines ({sp['small_mac']:,} Mac rows, "
        f"{sp['small_win']:,} Windows rows), so it is not simply a Mac / Windows split.", body))
    story.append(Paragraph(
        f"Most of the 30 branches drawn are big clusters of tens to over a thousand rows. {tiny} of them hold fewer "
        f"than 10 rows and {len(lone)} are single rows. These small groups join the rest of the tree late, which gives their "
        "rows high anomaly scores. If we cut the tree into 8 clusters and compare them with "
        f"the 8 workload types, the match is weak (adjusted Rand index {r['ari']:.2f}, normalised mutual information "
        f"{r['nmi']:.2f}). So the branches follow how heavy the load is more than which workload produced it.", body))
    story.append(pic(f1, 5.4 * inch))
    story.append(Spacer(1, 6))

    # ---------------- 4 ----------------
    story.append(Paragraph("4. Anomaly detection rate", h2))
    story.append(Paragraph(
        f"Ward linkage<br/>Test samples: {n:,} &nbsp; Detected anomalies: {w['flagged']} &nbsp; "
        f"Detected anomaly rate: {pct(w['flag_rate'], 2)}", mono))
    story.append(Paragraph(
        f"The rate is about 10% because the rule flags the top 10% of scores ({expected_flags} rows). It comes out "
        f"at {w['flagged']} because {r['ties_at_cut']} rows share exactly the same score at the cut-off and all of them "
        "are flagged. The 10% is the operating "
        "point we chose, the same one used for Isolation Forest and COPOD. It is not something the data told us, "
        "and a different cut-off would flag a different share. What the data does show is which rows score highest, see the charts and tables below.", body))
    story.append(pic(f2, 5.4 * inch))
    story.append(Spacer(1, 4))
    t1 = table([["workload_type", "flagged"]] + [[k, pct(v)] for k, v in r["by_type"].items()], [1.7 * inch, 0.9 * inch], pad=2)
    t2 = table([["intensity", "flagged"]] + [[k, pct(r["by_intensity"][k])] for k in ["high", "medium", "low"]],
               [1.2 * inch, 0.9 * inch], pad=2)
    side = Table([[t1, t2]], colWidths=[3.2 * inch, 2.6 * inch])
    side.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(side)
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"Bursty rows are flagged more often than stress rows ({pct(r['by_type']['bursty'])} against "
        f"{pct(r['by_type']['stress'])}), and high and medium intensity rows more than low ones. That fits what "
        "bursty and stress are: bursty alternates between full CPU load and idle, so many of its rows sit far from "
        "everything else. The stress stand-in only rewards stress rows, so the extra bursty flags count against the "
        "ROC-AUC even though they may be reasonable.", body))

    # ---------------- 5 ----------------
    story.append(Paragraph("5. Which clustering method we used and why", h2))
    story.append(Paragraph(
        "We used agglomerative (bottom-up) hierarchical clustering with Ward linkage.", body))
    story.append(Paragraph(
        "<b>Why agglomerative and not divisive.</b> scipy and scikit-learn do not have divisive clustering, so it "
        "would have to be written by hand, and it is slower for the same data. Agglomerative gives a proper "
        "dendrogram with a merge height at every step, which is what our score is built from.", body))
    story.append(Paragraph(
        "<b>Why Ward.</b> We picked it before running anything. For numeric data it is the usual first choice. It "
        "builds compact clusters of similar size, so a row that does not fit any group has to join late, which is "
        "exactly what the score measures.", body))
    story.append(Paragraph(
        "We also ran average, complete and single linkage to see if the choice mattered:", lead))
    rows = [["Linkage", "ROC-AUC vs stress", "Rows flagged"]]
    for key, name in [("ward", "Ward (used)"), ("average", "Average"), ("complete", "Complete"), ("single", "Single")]:
        rows.append([name, f"{L[key]['auc']:.3f}", f"{L[key]['flagged']} ({pct(L[key]['flag_rate'])})"])
    story.append(table(rows, [2.2 * inch, 1.5 * inch, 1.6 * inch]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"Ward is not the top scorer. Average linkage is {L['average']['auc'] - w['auc']:.3f} higher, which is too "
        "small a gap to matter, so we stayed with the method we planned to use. Single linkage is lowest, which "
        "fits its habit of joining rows through chains of nearby points and so hiding outliers.", body))

    # ---------------- limits ----------------
    story.append(Paragraph("Things to keep in mind", h2))
    story.append(Paragraph(
        "Hierarchical clustering has no fit and predict step. It clusters the rows it is given, so a new row "
        "cannot be scored without rebuilding the tree. Isolation Forest and COPOD can score new rows, which makes "
        "them the more useful choice for deployment.", body))
    story.append(Paragraph(
        f"It also does not scale well. The distance matrix for the {n:,} test rows is about {n_pairs / 1e6:.0f} "
        "million values, which is fine. For all 42,923 rows it would be about 921 million values, around 7.4 GB, "
        "which is too much for this machine. The other scripts in this project (the classifiers and the earlier "
        "anomaly detectors) still use network_packets_sent and network_packets_recv as features, and we have not "
        "checked what that does to them.", body))
    story.append(Spacer(1, 4))
    story.append(Paragraph("Script: dendrogram_anomaly_detection.py (produces this report).", small))

    def page_no(canvas, doc):
        canvas.setFont("Helvetica", 8)
        canvas.drawCentredString(letter[0] / 2, 0.5 * inch, str(doc.page))

    doc = SimpleDocTemplate(OUT_PDF, pagesize=letter, leftMargin=0.9 * inch, rightMargin=0.9 * inch,
                            topMargin=0.8 * inch, bottomMargin=0.8 * inch,
                            title="Dendrogram based anomaly detection")
    doc.build(story, onFirstPage=page_no, onLaterPages=page_no)

print(f"saved {OUT_PDF}")
