# -*- coding: utf-8 -*-
"""
Makes the PDF that puts the three classifiers side by side: LightGBM (Arshita), XGBoost (Avichal) and Random Forest (Ujjwal).
Same questions for each person: setup, result, what it adds and what is open. Names are in alphabetical order.

Usage:
  python generate_team_comparison_pdf.py
"""

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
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
                           fontSize=13.5, textColor=INK, spaceBefore=9, spaceAfter=5))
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
        topMargin=0.45 * inch, bottomMargin=0.45 * inch,
        leftMargin=0.7 * inch, rightMargin=0.7 * inch,
        title="Team Approach Comparison",
    )
    story = []

    def h2(text):
        story.append(Paragraph(text, styles["H2Custom"]))

    def para(text, style="BodyCustom"):
        story.append(Paragraph(text, styles[style]))

    def table(rows, widths, **kw):
        t = Table(rows, colWidths=[w * inch for w in widths])
        t.setStyle(table_style(**kw))
        story.append(t)
        story.append(Spacer(1, 6))

    para("WORKLOAD CLASSIFICATION AND ANOMALY CROSS-CHECK", "Eyebrow")
    para("Team Approach Comparison", "H1Custom")
    para("Arshita, Avichal and Ujjwal each built a classifier on the same dataset (ALL_MERGED_PREPROCESSED_V3.csv, 42,923 rows, "
         "216 runs). This report puts them side by side: how each was set up, what it scored, what it adds and what is still open.",
         "Dek")

    h2("1. The three setups")
    table([
        ["Choice", "Arshita", "Avichal", "Ujjwal"],
        ["Model", "LightGBM", "XGBoost", "Random Forest (300 trees)"],
        ["Kept together in a fold", "workload_id (85 groups)", "run_id (216 groups)", "run_id (216 groups)"],
        ["Classes balanced in folds", "No", "No", "Yes"],
        ["Missing GPU value", "column median", "0", "-999"],
        ["Features", "111, raw and scaled", "raw, engineered, one-hot", "54 scaled"],
        ["Main score", "held-out split", "held-out split", "average of 3 folds"],
    ], [1.65, 1.7, 1.7, 1.75])
    para("All three keep rows of one run on one side of a split. How a missing GPU value is filled does not explain any difference: "
         "changing 0 to -999 in the XGBoost setup moved test accuracy by 0.005, which is within normal variation.")

    h2("2. Each person's own result")
    table([
        ["Person and model", "3-fold accuracy", "3-fold macro F1", "Held-out accuracy", "Held-out macro F1"],
        ["Arshita, LightGBM", "38.2% ± 3.0%", "0.361 ± 0.01", "66.7%", "0.613"],
        ["Avichal, XGBoost", "about 59-62%", "about 0.57-0.62", "about 61.2%", "about 0.619"],
        ["Ujjwal, Random Forest", "56.7% ± 1.6%", "0.549 ± 0.007", "not measured", "not measured"],
    ], [1.75, 1.25, 1.3, 1.3, 1.3])
    para("These rows cannot be ranked against each other, because each uses different folds. Avichal's figures are approximate: they "
         "were copied from a chat table.", "NoteCustom")

    h2("3. All three on the same folds")
    para("The fair comparison trains every model on the same rows. It also shows why whole runs must be kept together.")
    table([
        ["Split", "LightGBM", "XGBoost", "Random Forest", "Test rows already seen"],
        ["Random 80/20", "99.85%", "99.74%", "99.66%", "100%"],
        ["Random 3-fold", "99.79%", "99.69%", "99.57%", "100%"],
        ["Whole runs kept together, 3-fold", "52.49%", "50.97%", "56.73%", "0%"],
    ], [2.1, 0.9, 0.9, 1.1, 1.95], highlight_rows=[3])
    para("With a random split every model looks almost perfect, because it has already seen the run it is tested on. With whole runs "
         "kept apart the three are within six points of each other, and Random Forest is slightly ahead. The backend uses it for that "
         "reason. The benchmark uses its own model settings, so it is not each person's full pipeline.")

    h2("4. The same two classes are hard for everyone")
    table([
        ["Class", "Arshita, LightGBM", "Avichal, XGBoost", "Ujjwal, Random Forest"],
        ["gpu_intensive", "P 0.29 / R 0.96 / F1 0.45", "P 0.18 / R 0.93 / F1 0.30", "P 0.34 / R 0.25 / F1 0.29"],
        ["normal", "P 0.00 / R 0.00 / F1 0.00", "P 0.04 / R 0.01 / F1 0.02", "P 0.28 / R 0.21 / F1 0.24"],
    ], [1.1, 1.9, 1.9, 1.9])
    para("P is precision, R is recall.", "NoteCustom")
    para("Three people, three models and three scripts find the same thing, so it comes from the data and not from one script. GPU "
         "load overlaps with other work that also uses the GPU; removing the GPU readings lowered recall and did not help precision. "
         "Normal has no pattern of its own and looks like a light version of every other class. This shared finding is the most "
         "useful result of the comparison.")

    h2("5. Anomaly detection cross-check")
    para("There are no true anomaly labels, so stress runs stand in for unusual ones.", "SectionSub")
    table([
        ["Method", "Avichal (missing GPU = 0)", "Ujjwal (missing GPU = -999)"],
        ["Isolation Forest", "0.723", "0.683"],
        ["COPOD", "0.695", "0.682"],
        ["ECOD", "0.688", "0.676"],
    ], [1.8, 2.3, 2.4])
    para("Figures are ROC-AUC against stress. Two separate scripts agree within 0.04, which supports both. Arshita's Isolation Forest "
         "reports the share of rows flagged instead of a ROC-AUC, so it is not in the table.")

    h2("6. What each approach adds and what is open")
    table([[Paragraph(c, styles["NoteCustom"]) for c in row] for row in [
        ["<b>Person</b>", "<b>What it adds</b>", "<b>Still open</b>"],
        ["Arshita", "The highest held-out score of the three (66.7%), and the strictest grouping: whole workloads are kept apart, not only runs.",
         "The 3-fold average is lower than the held-out score, probably because 85 groups make uneven folds. Normal is never predicted correctly."],
        ["Avichal", "The widest set of anomaly detectors (Isolation Forest, COPOD, ECOD, Autoencoder, One-Class SVM, LOF, PCA), and the idea of using stress as a stand-in label.",
         "Balancing the classes in the folds should make the averages steadier. A missing GPU value filled with 0 looks like an idle GPU."],
        ["Ujjwal", "The comparison of splits, balanced folds with a check that no run is on both sides, and the same-fold benchmark.",
         "No held-out score was measured. GPU-intensive recall is low (0.25), and normal is confused with other classes."],
    ]], [0.8, 3.1, 3.0])

    h2("7. What the team takes from this")
    para("Keep whole runs together and balance the classes in every split, so that scores can be compared. Report the average over "
         "folds next to any held-out score. Use Random Forest in the backend for now. Keep Avichal's set of detectors and stress "
         "stand-in for anomaly work, and test Arshita's stricter grouping as a check on new workloads.")

    story.append(Spacer(1, 8))
    para("Sources: workload_classification_lightgbm.ipynb, anomaly_detection.ipynb (Arshita) | 01_workload_classification_xgboost.py, "
         "02_anomaly_detection.py (Avichal) | train_classifiers_stratgroupkfold.py, diagnose_inflated_accuracy.py, "
         "anomaly_detection_iforest_copod.py, replicate_avichal_gpu_test.py (Ujjwal)", "NoteCustom")

    doc.build(story)
    print("Saved: Team_Approach_Comparison.pdf")


if __name__ == "__main__":
    build()
