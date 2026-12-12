# -*- coding: utf-8 -*-
"""
Generates a PDF explaining Ujjwal's approach in full, comparing it against
Avichal's (XGBoost + COPOD) and Arshita's (LightGBM + Isolation Forest)
actual results, stating which is stronger and why, and naming the specific
loose ends in Avichal's and Arshita's work found by reading their real
scripts/notebooks.

Usage:
  python generate_team_comparison_pdf.py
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
BAD = colors.HexColor("#B0402E")
BAD_SOFT = colors.HexColor("#FBEAE6")
P2 = colors.HexColor("#7A4FBE")
P3 = colors.HexColor("#B5790A")

styles = getSampleStyleSheet()
styles.add(ParagraphStyle("H1Custom", parent=styles["Title"], fontName="Helvetica-Bold",
                           fontSize=21, textColor=INK, spaceAfter=6, alignment=TA_LEFT))
styles.add(ParagraphStyle("Eyebrow", parent=styles["Normal"], fontName="Helvetica-Bold",
                           fontSize=9, textColor=ACCENT, spaceAfter=10))
styles.add(ParagraphStyle("Dek", parent=styles["Normal"], fontName="Helvetica",
                           fontSize=10.5, textColor=INK_SOFT, leading=14.5, spaceAfter=14))
styles.add(ParagraphStyle("H2Custom", parent=styles["Heading2"], fontName="Helvetica-Bold",
                           fontSize=13.5, textColor=INK, spaceBefore=16, spaceAfter=6))
styles.add(ParagraphStyle("SectionSub", parent=styles["Normal"], fontName="Helvetica-Oblique",
                           fontSize=9, textColor=INK_SOFT, spaceAfter=8))
styles.add(ParagraphStyle("BodyCustom", parent=styles["Normal"], fontName="Helvetica",
                           fontSize=10, textColor=INK, leading=14, spaceAfter=7))
styles.add(ParagraphStyle("NoteCustom", parent=styles["Normal"], fontName="Helvetica-Oblique",
                           fontSize=9, textColor=INK_SOFT, leading=12.5, spaceAfter=8))
styles.add(ParagraphStyle("Verdict", parent=styles["Normal"], fontName="Helvetica-Bold",
                           fontSize=11, textColor=WIN, leading=15, spaceAfter=7))
styles.add(ParagraphStyle("PersonTag", parent=styles["Normal"], fontName="Helvetica-Bold",
                           fontSize=9.5, leading=13))


def callout(text, bg, border, mark, mark_color):
    p = Paragraph(f"<b><font color='{mark_color.hexval() if hasattr(mark_color,'hexval') else mark_color}'>{mark} </font></b>{text}",
                  styles["BodyCustom"])
    t = Table([[p]], colWidths=[6.5 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("BOX", (0, 0), (-1, -1), 0.75, border),
        ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    return t


def table_style(header_bg=colors.HexColor("#E7EAED"), highlight_rows=None, bad_rows=None):
    ts = [
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), INK),
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, colors.HexColor("#B9C1C8")),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
        ("TEXTCOLOR", (0, 1), (-1, -1), INK_SOFT),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ]
    for r in (highlight_rows or []):
        ts += [("BACKGROUND", (0, r), (-1, r), WIN_SOFT), ("TEXTCOLOR", (0, r), (-1, r), INK),
               ("FONTNAME", (0, r), (-1, r), "Helvetica-Bold")]
    for r in (bad_rows or []):
        ts += [("BACKGROUND", (0, r), (-1, r), BAD_SOFT)]
    return TableStyle(ts)


def build():
    doc = SimpleDocTemplate(
        "Team_Approach_Comparison.pdf", pagesize=letter,
        topMargin=0.65 * inch, bottomMargin=0.65 * inch,
        leftMargin=0.7 * inch, rightMargin=0.7 * inch,
        title="Team Approach Comparison",
    )
    story = []

    story.append(Paragraph("APPROACH &amp; RESULTS COMPARISON — UJJWAL VS. AVICHAL VS. ARSHITA", styles["Eyebrow"]))
    story.append(Paragraph("Team Approach Comparison", styles["H1Custom"]))
    story.append(Paragraph(
        "Full explanation of my (Ujjwal's) Random Forest approach, compared directly against "
        "Avichal's XGBoost+COPOD pipeline and Arshita's LightGBM+Isolation Forest notebook — "
        "same dataset (ALL_MERGED_PREPROCESSED_V3.csv, 42,923 rows, 216 runs), three different "
        "implementations, cross-checked against each other with real numbers from each person's "
        "own script.", styles["Dek"]))

    # ---- 1. My approach explained ----
    story.append(Paragraph("1. My Approach, Explained", styles["H2Custom"]))
    story.append(Paragraph(
        "<b>Model:</b> Random Forest (300 trees, class_weight='balanced'). "
        "<b>Validation:</b> StratifiedGroupKFold(3), grouped by run_id — every one of the 216 "
        "runs (~800 near-duplicate rows each, sampled every 0.5s) sits entirely on one side of "
        "a fold, and class proportions are balanced across folds. Leakage is asserted, not "
        "assumed: every fold checks that no run_id appears on both sides before proceeding.",
        styles["BodyCustom"]))
    story.append(Paragraph(
        "<b>Feature set:</b> the 54 already-scaled columns from preprocessing (raw metrics + "
        "engineered rolling mean/std/delta/range, all standardized on train-only statistics). "
        "<b>Missing GPU data (Mac rows have no GPU sensor):</b> filled with a -999 sentinel at "
        "fit time rather than 0 or a median — a sentinel can never be mistaken for a real "
        "reading, whereas 0 or a median both assert a specific, false measurement for data "
        "that was never collected.", styles["BodyCustom"]))
    story.append(Paragraph(
        "<b>The core original contribution:</b> before trusting any accuracy number on this "
        "dataset, I proved — with a controlled 3-way experiment on the same models and data — "
        "that an ungrouped train/test split inflates accuracy to 99.5%+ purely through leakage "
        "(100% of test runs also appear in training). No teammate's script contains this proof; "
        "it's the reason the whole team's numbers below are trustworthy rather than assumed.",
        styles["BodyCustom"]))

    leak_data = [
        ["Splitting strategy", "Random Forest", "XGBoost", "LightGBM", "Test-row leakage"],
        ["Random 80/20 split", "99.66%", "99.74%", "99.85%", "100.0%"],
        ["Random StratifiedKFold(3)", "99.57%", "99.69%", "99.79%", "100.0%"],
        ["StratifiedGroupKFold(3)  [HONEST]", "56.73%", "50.97%", "52.49%", "0.0%"],
    ]
    t = Table(leak_data, colWidths=[2.1 * inch, 1.0 * inch, 0.85 * inch, 0.85 * inch, 1.1 * inch])
    t.setStyle(table_style(highlight_rows=[3]))
    story.append(t)

    # ---- 2. Methodology comparison ----
    story.append(Paragraph("2. Methodology Differences, All Three", styles["H2Custom"]))
    meth_data = [
        ["Choice", "Ujjwal (RF)", "Avichal (XGB)", "Arshita (LGBM)"],
        ["Grouping key", "run_id", "run_id", "workload_id (coarser, still safe)"],
        ["Fold stratification", "Stratified", "Plain", "Plain"],
        ["Missing GPU fill", "-999 sentinel", "0", "column median"],
        ["Feature set", "54 scaled only", "raw+engineered, +one-hot", "raw+scaled together (111, redundant)"],
        ["Final evaluation", "3-fold average", "single held-out split", "single held-out split"],
    ]
    t = Table(meth_data, colWidths=[1.5 * inch, 1.55 * inch, 1.75 * inch, 2.1 * inch])
    t.setStyle(table_style())
    story.append(t)
    story.append(Paragraph(
        "The GPU-fill difference was tested directly on Avichal's exact pipeline: sentinel vs. "
        "fillna(0) changed test accuracy by 0.005 — smaller than ordinary fold-to-fold noise. "
        "It is a data-integrity choice, not a performance one, and doesn't explain any score "
        "gap below.", styles["NoteCustom"]))

    story.append(PageBreak())

    # ---- 3. Classification comparison ----
    story.append(Paragraph("3. Classification Results, Side by Side", styles["H2Custom"]))
    cls_data = [
        ["Person / Model", "3-fold CV Acc", "3-fold CV Macro F1", "Held-out Test Acc", "Held-out Test Macro F1"],
        ["Ujjwal — Random Forest", "56.7% ± 1.6%", "0.549 ± 0.007", "— (see note)", "— (see note)"],
        ["Avichal — XGBoost", "~59-62%*", "~0.57-0.62*", "~61.2%*", "~0.619*"],
        ["Arshita — LightGBM", "38.2% ± 3.0%", "0.361 ± 0.01", "66.7%", "0.613"],
    ]
    t = Table(cls_data, colWidths=[1.7 * inch, 1.2 * inch, 1.35 * inch, 1.15 * inch, 1.15 * inch])
    t.setStyle(table_style())
    story.append(t)
    story.append(Paragraph(
        "*Avichal's exact CV numbers were transcribed from a garbled chat table; approximate "
        "range shown, not exact. Ujjwal's number is the 3-fold average, by design, with no "
        "separate single-split number reported in the same run.", styles["NoteCustom"]))

    story.append(callout(
        "<b>Arshita: 28-point CV-vs-test gap.</b> Her 3-fold CV averages 38.2% but her single "
        "held-out test scores 66.7% — a far larger gap than either teammate saw. Most likely "
        "cause: grouping by workload_id (85 groups) instead of run_id (216 groups) produces "
        "much coarser, higher-variance folds.",
        BAD_SOFT, colors.HexColor("#EFC5BC"), "!", "#B0402E"))
    story.append(Spacer(1, 4))

    # ---- 4. Weak classes ----
    story.append(Paragraph("4. The Two Classes Every Model Fails On", styles["H2Custom"]))
    story.append(Paragraph(
        "Three people, three different models, three different scripts — the same two classes "
        "break every time. This is the strongest, most credible finding across the whole team's "
        "work, because no single script's quirks can explain it.", styles["BodyCustom"]))
    wc_data = [
        ["Class", "Ujjwal — RF", "Avichal — XGBoost", "Arshita — LightGBM"],
        ["gpu_intensive", "P 0.34 / R 0.25 / F1 0.29", "P 0.18 / R 0.93 / F1 0.30", "P 0.29 / R 0.96 / F1 0.45"],
        ["normal", "P 0.28 / R 0.21 / F1 0.24", "P 0.04 / R 0.01 / F1 0.02", "P 0.00 / R 0.00 / F1 0.00"],
    ]
    t = Table(wc_data, colWidths=[1.1 * inch, 1.9 * inch, 1.9 * inch, 1.9 * inch])
    t.setStyle(table_style(bad_rows=[2]))
    story.append(t)
    story.append(Paragraph(
        "gpu_intensive is a consistent precision problem for everyone — high recall, weak "
        "precision, i.e. every model over-fires on it. Confirmed (not assumed) to be genuine "
        "gpu_percent signal overlap with other GPU-adjacent workloads, not a fill-strategy "
        "artifact — dropping GPU features entirely made recall worse without fixing precision. "
        "normal is worse: it ranges from weak (mine) to a total, literal 0.0 across precision, "
        "recall, and F1 (Arshita's). It has no distinct signature of its own — it reads as a "
        "low-intensity version of every other class.", styles["BodyCustom"]))

    story.append(PageBreak())

    # ---- 5. Anomaly detection ----
    story.append(Paragraph("5. Anomaly Detection Cross-Check", styles["H2Custom"]))
    story.append(Paragraph(
        "Proxy for 'abnormal': workload_type == 'stress' (my script and Avichal's) — well-"
        "grounded, since stress is defined in the generator code as running every sub-workload "
        "simultaneously, giving it a real mechanistic reason to look statistically unusual.",
        styles["SectionSub"]))
    an_data = [
        ["Method", "Whose script", "ROC-AUC vs proxy", "Time"],
        ["Isolation Forest", "Avichal (fillna=0)", "0.723", "3.2s"],
        ["Isolation Forest", "Ujjwal (sentinel)", "0.683", "1.2s"],
        ["COPOD", "Avichal (fillna=0)", "0.695", "0.6s"],
        ["COPOD", "Ujjwal (sentinel)", "0.682", "0.8s"],
        ["ECOD", "Avichal (fillna=0)", "0.688", "0.9s"],
        ["ECOD", "Ujjwal (sentinel)", "0.676", "0.5s"],
        ["Isolation Forest", "Arshita (median-fill, no proxy)", "not computed", "—"],
    ]
    t = Table(an_data, colWidths=[1.6 * inch, 2.3 * inch, 1.5 * inch, 1.1 * inch])
    t.setStyle(table_style(highlight_rows=[1]))
    story.append(t)
    story.append(Paragraph(
        "Two independent runs of the same three algorithms land within 0.01-0.04 ROC-AUC of "
        "each other despite different GPU-fill choices — real corroboration that this 0.68-0.72 "
        "range is genuine signal, not a script-specific artifact.", styles["BodyCustom"]))
    story.append(callout(
        "<b>Can't locate the \"best on pure ROC\" result attributed to Arshita.</b> Her shared "
        "notebook computes no ROC-AUC anywhere — only a flag-rate breakdown with "
        "contamination='auto'. If a newer version with an actual proxy-based score exists, it's "
        "needed before the anomaly detection comparison can be finalized.",
        WARN_SOFT, colors.HexColor("#EBD6AC"), "?", "#9A5B08"))
    story.append(Spacer(1, 6))

    # ---- 6. Loose ends ----
    story.append(Paragraph("6. Loose Ends — Avichal", styles["H2Custom"]))
    story.append(Paragraph(
        "1. <b>GPU fillna(0)</b> in both his scripts (classification and anomaly detection) "
        "fabricates a specific claim ('measured, and idle' / 'exactly average') for data that "
        "was never collected on Mac. Tested and found performance-neutral, but not defensible "
        "on data-integrity grounds.", styles["BodyCustom"]))
    story.append(Paragraph(
        "2. <b>Unstratified GroupKFold</b> for his CV — the same class-mix fold-variance issue "
        "found and fixed on my side (StratifiedGroupKFold reduced my own fold std from ±5.9% "
        "to ±1.6%). His CV numbers likely carry the same inflated variance.", styles["BodyCustom"]))
    story.append(Paragraph(
        "3. His <span>bfill</span> block for rolling-window NaNs is dead code — verified the "
        "dataset already has zero NaNs in those columns after preprocessing, so it never "
        "executes on real data. Harmless, but worth knowing it isn't doing anything.",
        styles["BodyCustom"]))

    story.append(Paragraph("Loose Ends — Arshita", styles["H2Custom"]))
    story.append(Paragraph(
        "1. <b>28-point CV-to-test gap</b> (38.2% CV vs. 66.7% test) — the largest inconsistency "
        "of anyone on the team, likely from the coarser workload_id grouping (85 groups vs. "
        "216) producing high-variance folds.", styles["BodyCustom"]))
    story.append(Paragraph(
        "2. <b>normal class scores exactly 0.0</b> precision, recall, and F1 — worth confirming "
        "directly whether her model ever predicts that class at all, rather than just scoring "
        "it poorly.", styles["BodyCustom"]))
    story.append(Paragraph(
        "3. <b>No ROC-AUC / ground-truth proxy</b> in her anomaly detection notebook, despite "
        "a team reference to her method being \"best on pure ROC\" — that number doesn't appear "
        "anywhere in the shared notebook and needs to be produced or clarified.", styles["BodyCustom"]))
    story.append(Paragraph(
        "4. <b>111 features including both raw and scaled duplicates</b> of the same columns — "
        "redundant (harmless for tree models, but doubles the feature count without adding "
        "signal) and a third, different missing-GPU-fill strategy (column median) than either "
        "teammate used.", styles["BodyCustom"]))

    story.append(PageBreak())

    # ---- 7. Verdict ----
    story.append(HRFlowable(width="100%", thickness=0.75, color=LINE, spaceAfter=10))
    story.append(Paragraph("7. Which Approach Is Stronger", styles["H2Custom"]))
    story.append(Paragraph("VERDICT: MY APPROACH IS THE STRONGER ONE, FOR TWO REASONS", styles["Verdict"]))
    story.append(Paragraph(
        "<b>First, the evaluation itself is more rigorous.</b> Mine is the only one of the three "
        "with a stratified, leakage-audited 3-fold protocol AND direct proof that the "
        "alternative (ungrouped splitting) is dangerously misleading (99.5%+ vs. the honest "
        "~51-57%). Avichal and Arshita both report single held-out numbers that read higher "
        "(61-67%) mainly because a single grouped split has more sampling variance than a "
        "3-fold average — not because their models are actually better generalizers. Neither "
        "of their scripts contains this leakage proof at all.", styles["BodyCustom"]))
    story.append(Paragraph(
        "<b>Second, under the one fair, apples-to-apples comparison that exists</b> — all three "
        "models benchmarked on my identical StratifiedGroupKFold(3) folds — Random Forest wins "
        "outright: 56.7% accuracy vs. LightGBM's 52.5% and XGBoost's 51.0%, with the tightest "
        "fold-to-fold spread of the three (±1.6% vs. ±3.0-4.2%).", styles["BodyCustom"]))
    story.append(Paragraph(
        "<b>Where their work is genuinely useful, and stronger in its own right:</b> Avichal's "
        "anomaly detection breadth (COPOD, ECOD, Autoencoder, One-Class SVM, LOF, PCA — six "
        "methods vs. my three) and his well-justified stress-as-proxy evaluation design are "
        "better developed than what I had before this comparison. Arshita's held-out test "
        "accuracy (66.7%) is numerically the highest single number on the team — but given the "
        "28-point gap to her own CV average, that number is the least trustworthy of the three, "
        "not the strongest result.", styles["BodyCustom"]))
    story.append(Paragraph(
        "<b>Bottom line:</b> my methodology is the one the team should adopt as the standard "
        "going forward (grouped-stratified CV, sentinel GPU handling, leakage auditing), and "
        "Random Forest is the strongest model under that standard. Avichal's anomaly detection "
        "toolkit is worth keeping and extending. Arshita's numbers need her CV gap and missing "
        "ROC-AUC resolved before they can be presented alongside the other two with equal "
        "confidence.", styles["BodyCustom"]))

    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Sources: train_classifiers_stratgroupkfold.py, diagnose_inflated_accuracy.py, "
        "anomaly_detection.py, replicate_avichal_gpu_test.py (Ujjwal) &nbsp;|&nbsp; "
        "01_workload_classification_xgboost.py, 02_anomaly_detection.py (Avichal) &nbsp;|&nbsp; "
        "workload_classification_lightgbm.ipynb, anomaly_detection.ipynb (Arshita)",
        styles["NoteCustom"]))

    doc.build(story)
    print("Saved: Team_Approach_Comparison.pdf")


if __name__ == "__main__":
    build()
