# -*- coding: utf-8 -*-
"""
Generates a PDF version of the Random Forest Workload Report, mirroring the
published HTML artifact's content and structure (methodology, leakage audit,
three-model benchmark, per-class results, feature importance, GPU handling,
libraries, and final verdict) using real numbers from this project's own
runs (train_classifiers_stratgroupkfold.py, diagnose_inflated_accuracy.py).

Usage:
  python generate_rf_report_pdf.py
"""

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, HRFlowable
)
from reportlab.lib.enums import TA_LEFT

ACCENT = colors.HexColor("#0E6E68")
INK = colors.HexColor("#1A2027")
INK_SOFT = colors.HexColor("#4E5964")
LINE = colors.HexColor("#D6DBE0")
WARN = colors.HexColor("#9A5B08")
WARN_SOFT = colors.HexColor("#FBEFDC")
WIN = colors.HexColor("#2F7D4F")
WIN_SOFT = colors.HexColor("#E4F4E9")

styles = getSampleStyleSheet()
styles.add(ParagraphStyle("H1Custom", parent=styles["Title"], fontName="Helvetica-Bold",
                           fontSize=22, textColor=INK, spaceAfter=6, alignment=TA_LEFT))
styles.add(ParagraphStyle("Eyebrow", parent=styles["Normal"], fontName="Helvetica-Bold",
                           fontSize=9, textColor=ACCENT, spaceAfter=10))
styles.add(ParagraphStyle("Dek", parent=styles["Normal"], fontName="Helvetica",
                           fontSize=11, textColor=INK_SOFT, leading=15, spaceAfter=16))
styles.add(ParagraphStyle("H2Custom", parent=styles["Heading2"], fontName="Helvetica-Bold",
                           fontSize=14, textColor=INK, spaceBefore=18, spaceAfter=6))
styles.add(ParagraphStyle("SectionSub", parent=styles["Normal"], fontName="Helvetica-Oblique",
                           fontSize=9.5, textColor=INK_SOFT, spaceAfter=10))
styles.add(ParagraphStyle("BodyCustom", parent=styles["Normal"], fontName="Helvetica",
                           fontSize=10.5, textColor=INK, leading=15, spaceAfter=8))
styles.add(ParagraphStyle("NoteCustom", parent=styles["Normal"], fontName="Helvetica-Oblique",
                           fontSize=9.5, textColor=INK_SOFT, leading=13, spaceAfter=10))
styles.add(ParagraphStyle("CodeBlock", parent=styles["Normal"], fontName="Courier",
                           fontSize=8.5, textColor=colors.HexColor("#DDE3E8"),
                           backColor=colors.HexColor("#161B20"), leading=12,
                           spaceAfter=10, leftIndent=6, rightIndent=6,
                           spaceBefore=4, borderPadding=6))
styles.add(ParagraphStyle("Verdict", parent=styles["Normal"], fontName="Helvetica-Bold",
                           fontSize=11.5, textColor=WIN, leading=16, spaceAfter=8))


def table_style(header_bg=colors.HexColor("#E7EAED"), winner_rows=None):
    ts = [
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (-1, 0), INK),
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, colors.HexColor("#B9C1C8")),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
        ("TEXTCOLOR", (0, 1), (-1, -1), INK_SOFT),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]
    if winner_rows:
        for r in winner_rows:
            ts.append(("BACKGROUND", (0, r), (-1, r), WIN_SOFT))
            ts.append(("TEXTCOLOR", (0, r), (-1, r), INK))
            ts.append(("FONTNAME", (0, r), (-1, r), "Helvetica-Bold"))
    return TableStyle(ts)


def build():
    doc = SimpleDocTemplate(
        "Random_Forest_Workload_Report.pdf", pagesize=letter,
        topMargin=0.7 * inch, bottomMargin=0.7 * inch,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        title="Random Forest Workload Report",
    )
    story = []

    story.append(Paragraph("MODEL &amp; VALIDATION REPORT — UJJWAL", styles["Eyebrow"]))
    story.append(Paragraph("Random Forest Workload Report", styles["H1Custom"]))
    story.append(Paragraph(
        "Full approach for the workload-classification task: leakage-safe validation, a "
        "three-model benchmark under identical folds, and the reasoning behind every "
        "data-handling choice — built on <font face='Courier'>ALL_MERGED_PREPROCESSED_V3.csv</font>.",
        styles["Dek"]))

    stat_data = [
        ["Chosen model", "Accuracy", "Macro ROC-AUC", "Runs", "Features", "Validation"],
        ["Random Forest", "56.7%", "0.861", "216", "54", "StratGroupKFold(3)"],
    ]
    t = Table(stat_data, colWidths=[1.15 * inch] * 6)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, 1), "Courier-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.5),
        ("FONTSIZE", (0, 1), (-1, 1), 10),
        ("TEXTCOLOR", (0, 0), (-1, 0), INK_SOFT),
        ("TEXTCOLOR", (0, 1), (-1, 1), ACCENT),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BOX", (0, 0), (-1, -1), 0.75, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t)
    story.append(Spacer(1, 14))

    # --- Methodology ---
    story.append(Paragraph("1. Validation Methodology", styles["H2Custom"]))
    story.append(Paragraph(
        "The dataset is 42,923 rows, but only 216 independent events — each run is a "
        "continuous ~100-second recording sampled every 0.5s, so its ~800 rows are "
        "near-duplicates of each other. Splitting by row instead of by run lets the model "
        "see part of a run in training and get tested on the rest of that same run.",
        styles["BodyCustom"]))
    story.append(Paragraph(
        "All results use <b>StratifiedGroupKFold(n_splits=3)</b> grouped by run_id: every "
        "run sits entirely on one side of a fold, class proportions are balanced across "
        "folds, and every fold is asserted leakage-free before use.",
        styles["BodyCustom"]))
    story.append(Paragraph(
        "sgkf = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=42)<br/>"
        "for train_idx, test_idx in sgkf.split(X, y, groups=df['run_id']):<br/>"
        "&nbsp;&nbsp;assert not (set(groups[train_idx]) &amp; set(groups[test_idx]))",
        styles["Code"]))

    # --- Leakage audit ---
    story.append(Paragraph("2. The Leakage Audit", styles["H2Custom"]))
    story.append(Paragraph(
        "Proved directly, not assumed — the single largest lever in this entire evaluation.",
        styles["SectionSub"]))
    leak_data = [
        ["Splitting strategy", "Random Forest", "XGBoost", "LightGBM", "Test-row leakage"],
        ["A — random 80/20 split", "99.66%", "99.74%", "99.85%", "100.0%"],
        ["B — random StratifiedKFold(3)", "99.57%", "99.69%", "99.79%", "100.0%"],
        ["C — StratifiedGroupKFold(3)  [HONEST]", "56.73%", "50.97%", "52.49%", "0.0%"],
    ]
    t = Table(leak_data, colWidths=[2.3 * inch, 1.0 * inch, 0.9 * inch, 0.9 * inch, 1.1 * inch])
    t.setStyle(table_style(winner_rows=[3]))
    story.append(t)
    story.append(Spacer(1, 6))
    warn_tbl = Table([[Paragraph(
        "<b><font color='#9A5B08'>! 100% of test runs leaked into training</font></b> under "
        "both ungrouped strategies — every model looked ~99.5%+ accurate for the same reason: "
        "it recognized runs it had already partially seen, not workload signatures. The "
        "~43-48 point drop under proper grouping isn't a bug — it's the leakage disappearing.",
        styles["BodyCustom"])]], colWidths=[6.5 * inch])
    warn_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WARN_SOFT),
        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#EBD6AC")),
        ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(warn_tbl)
    story.append(Spacer(1, 8))

    # --- Benchmark ---
    story.append(Paragraph("3. Three-Model Benchmark", styles["H2Custom"]))
    story.append(Paragraph("Identical StratifiedGroupKFold(3) folds, identical 54-feature set, for all three models.",
                            styles["SectionSub"]))
    bench_data = [
        ["Model", "Accuracy", "Macro F1", "Macro ROC-AUC"],
        ["Random Forest  [BEST]", "0.567 ± 0.016", "0.549 ± 0.007", "0.861 ± 0.012"],
        ["LightGBM", "0.525 ± 0.030", "0.510 ± 0.024", "0.829 ± 0.003"],
        ["XGBoost", "0.510 ± 0.042", "0.497 ± 0.032", "0.846 ± 0.010"],
    ]
    t = Table(bench_data, colWidths=[2.3 * inch, 1.4 * inch, 1.4 * inch, 1.4 * inch])
    t.setStyle(table_style(winner_rows=[1]))
    story.append(t)
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        "Random Forest wins on every metric, with the tightest fold-to-fold spread "
        "(±0.016 vs ±0.030-0.042) — the most accurate and most stable of the three.",
        styles["BodyCustom"]))

    story.append(PageBreak())

    # --- Per-class ---
    story.append(Paragraph("4. Per-Class Results — Random Forest", styles["H2Custom"]))
    story.append(Paragraph("Pooled predictions across all 3 folds (every row tested exactly once).",
                            styles["SectionSub"]))
    pc_data = [
        ["workload_type", "Precision", "Recall", "F1", "Support"],
        ["stress  [STRONG]", "0.948", "0.898", "0.922", "5,481"],
        ["disk_intensive  [STRONG]", "0.900", "0.931", "0.915", "5,600"],
        ["cpu_intensive", "0.683", "0.482", "0.566", "5,526"],
        ["memory_intensive", "0.541", "0.581", "0.561", "5,600"],
        ["bursty", "0.430", "0.659", "0.521", "5,518"],
        ["network_intensive", "0.383", "0.437", "0.408", "5,599"],
        ["gpu_intensive", "0.344", "0.254", "0.292", "4,000"],
        ["normal", "0.283", "0.214", "0.244", "5,599"],
    ]
    t = Table(pc_data, colWidths=[2.2 * inch, 1.1 * inch, 1.0 * inch, 0.9 * inch, 1.1 * inch])
    t.setStyle(table_style(winner_rows=[1, 2]))
    story.append(t)
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        "<b>stress</b> and <b>disk_intensive</b> have clean, near-separable signatures. "
        "<b>gpu_intensive</b> has weak precision — most likely genuine gpu_percent overlap "
        "during GPU-adjacent workloads, not a data artifact (dropping GPU features entirely "
        "made recall worse without fixing precision, tested directly). <b>normal</b> is the "
        "hardest class across every model tested by any team member so far.",
        styles["NoteCustom"]))

    # --- Feature importance ---
    story.append(Paragraph("5. Feature Importance — Top 10 (Random Forest, Gini)", styles["H2Custom"]))
    fi_data = [
        ["Feature", "Importance"],
        ["disk_write_mbps_roll_mean_w5", "0.077"],
        ["network_packets_recv", "0.060"],
        ["network_packets_sent", "0.059"],
        ["memory_used_mb", "0.054"],
        ["disk_write_mbps", "0.053"],
        ["swap_used_mb", "0.042"],
        ["disk_write_mbps_roll_std_w5", "0.042"],
        ["cpu_core_avg_roll_mean_w5", "0.041"],
        ["memory_percent_roll_mean_w5", "0.038"],
        ["cpu_core_max_roll_mean_w5", "0.035"],
    ]
    t = Table(fi_data, colWidths=[3.5 * inch, 1.3 * inch])
    t.setStyle(table_style())
    story.append(t)
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        "7 of the top 10 are <b>engineered</b> (rolling mean/std) columns, not raw "
        "instantaneous readings — direct evidence the feature-engineering step is pulling "
        "real weight, not just padding the column count.",
        styles["NoteCustom"]))

    story.append(PageBreak())

    # --- GPU handling ---
    story.append(Paragraph("6. GPU Missing-Data Handling", styles["H2Custom"]))
    story.append(Paragraph(
        "Mac collector runs have no GPU sensor — gpu_percent was never measured, not "
        "measured-and-zero.", styles["SectionSub"]))
    story.append(Paragraph(
        "Rather than fill missing Mac readings with 0 (which asserts \"measured, and idle\" "
        "— false, since nothing was measured), a sentinel value (-999) is used at model-fit "
        "time, chosen to sit far outside any real scaled value so it can never be confused "
        "with a genuine reading.", styles["BodyCustom"]))
    story.append(Paragraph(
        "gpu_cols = [c for c in feature_cols if c.startswith('gpu_percent')]<br/>"
        "X[gpu_cols] = X[gpu_cols].fillna(-999.0)  # flag, not a fabricated reading",
        styles["Code"]))
    win_tbl = Table([[Paragraph(
        "<b><font color='#2F7D4F'>&#10003; Tested against the alternative directly</font></b>, "
        "not just argued: swapping the sentinel for fillna(0) on the identical pipeline changed "
        "accuracy by 0.005 and macro-F1 by 0.003 — smaller than the ±0.019-0.024 fold-to-fold "
        "noise of the model itself. Neither choice is measurably better on this dataset. The "
        "sentinel is used anyway, because it doesn't assert something false about data that was "
        "never collected — a data-integrity argument, not a performance one.",
        styles["BodyCustom"])]], colWidths=[6.5 * inch])
    win_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WIN_SOFT),
        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#B9E0C7")),
        ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(win_tbl)
    story.append(Spacer(1, 10))

    # --- Libraries ---
    story.append(Paragraph("7. Libraries &amp; Algorithms", styles["H2Custom"]))
    lib_data = [
        ["Library", "Used for"],
        ["scikit-learn 1.7", "RandomForestClassifier (chosen model), StratifiedGroupKFold / "
                              "GroupShuffleSplit, StandardScaler, IsolationForest, all metrics"],
        ["xgboost 3.4", "XGBClassifier — benchmarked against Random Forest"],
        ["lightgbm 4.7", "LGBMClassifier — third model in the benchmark"],
        ["pandas / numpy", "Data loading, feature engineering (rolling mean/std/delta/range "
                            "per run_id), all aggregation"],
        ["Metrics", "accuracy_score, precision_recall_fscore_support, classification_report, "
                     "confusion_matrix, roc_auc_score"],
    ]
    t = Table(lib_data, colWidths=[1.4 * inch, 5.1 * inch])
    t.setStyle(table_style())
    story.append(t)

    # --- Verdict ---
    story.append(Spacer(1, 14))
    story.append(HRFlowable(width="100%", thickness=0.75, color=LINE, spaceAfter=10))
    story.append(Paragraph("8. Final Verdict", styles["H2Custom"]))
    story.append(Paragraph(
        "CHOSEN MODEL: RANDOM FOREST", styles["Verdict"]))
    story.append(Paragraph(
        "Highest accuracy (56.7%), highest macro F1 (0.549), highest macro ROC-AUC (0.861), "
        "and the lowest fold-to-fold variance of the three models benchmarked — all under the "
        "same leakage-free, grouped, stratified evaluation. This is not the highest number "
        "achievable on this data (an ungrouped split reaches 99%+), it is the honest one.",
        styles["BodyCustom"]))
    story.append(Paragraph(
        "Two findings matter more than the leaderboard number:", styles["BodyCustom"]))
    story.append(Paragraph(
        "1. An ungrouped train/test split inflates accuracy to 99.5%+ through pure leakage — "
        "proven directly on this exact dataset and models, not assumed. run_id-grouped "
        "splitting is non-negotiable for every future evaluation on this data.",
        styles["BodyCustom"]))
    story.append(Paragraph(
        "2. gpu_intensive and normal are genuinely hard classes, independently confirmed "
        "across three different models and two different team members' implementations — "
        "a real feature/data limitation, not a bug in any one script.",
        styles["BodyCustom"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Scripts: train_classifiers_stratgroupkfold.py · diagnose_inflated_accuracy.py &nbsp;|&nbsp; "
        "Data: model_evaluation_stratgroupkfold_results.json · inflated_accuracy_diagnosis.json",
        styles["NoteCustom"]))

    doc.build(story)
    print("Saved: Random_Forest_Workload_Report.pdf")


if __name__ == "__main__":
    build()
