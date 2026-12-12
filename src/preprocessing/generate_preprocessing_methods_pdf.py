# -*- coding: utf-8 -*-
"""
Generates a concise PDF version of the Preprocessing & Feature Methods
artifact: 6 preprocessing methods + 3 feature-engineering techniques used
to build ALL_MERGED_PREPROCESSED_V3.csv from ALL_MERGED_FINAL.csv.

Usage:
  python generate_preprocessing_methods_pdf.py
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

styles = getSampleStyleSheet()
styles.add(ParagraphStyle("H1Custom", parent=styles["Title"], fontName="Helvetica-Bold",
                           fontSize=20, textColor=INK, spaceAfter=6, alignment=TA_LEFT))
styles.add(ParagraphStyle("Eyebrow", parent=styles["Normal"], fontName="Helvetica-Bold",
                           fontSize=9, textColor=ACCENT, spaceAfter=8))
styles.add(ParagraphStyle("Dek", parent=styles["Normal"], fontName="Helvetica",
                           fontSize=10.5, textColor=INK_SOFT, leading=14, spaceAfter=12))
styles.add(ParagraphStyle("H2Custom", parent=styles["Heading2"], fontName="Helvetica-Bold",
                           fontSize=13.5, textColor=INK, spaceBefore=14, spaceAfter=2))
styles.add(ParagraphStyle("H2Sub", parent=styles["Normal"], fontName="Helvetica-Oblique",
                           fontSize=9, textColor=INK_SOFT, spaceAfter=8))
styles.add(ParagraphStyle("MethodName", parent=styles["Normal"], fontName="Helvetica-Bold",
                           fontSize=10, textColor=INK, leading=13))
styles.add(ParagraphStyle("MethodTag", parent=styles["Normal"], fontName="Courier",
                           fontSize=8, textColor=ACCENT, leading=11))
styles.add(ParagraphStyle("BodyCustom", parent=styles["Normal"], fontName="Helvetica",
                           fontSize=9.5, textColor=INK, leading=13, spaceAfter=4))
styles.add(ParagraphStyle("CodeBlock", parent=styles["Normal"], fontName="Courier",
                           fontSize=8, textColor=colors.HexColor("#DDE3E8"),
                           backColor=colors.HexColor("#161B20"), leading=11,
                           spaceAfter=8, leftIndent=6, rightIndent=6,
                           spaceBefore=4, borderPadding=6))


def method_row(name, tag, body_html):
    left = Table([[Paragraph(name, styles["MethodName"])],
                   [Paragraph(tag, styles["MethodTag"])]], colWidths=[1.7 * inch])
    left.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    right = Paragraph(body_html, styles["BodyCustom"])
    t = Table([[left, right]], colWidths=[1.7 * inch, 4.8 * inch])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEABOVE", (0, 0), (-1, 0), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


def callout(text, bg=WARN_SOFT, border=colors.HexColor("#EBD6AC"), mark="!", mark_color="#9A5B08"):
    p = Paragraph(f"<b><font color='{mark_color}'>{mark} </font></b>{text}", styles["BodyCustom"])
    t = Table([[p]], colWidths=[6.5 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("BOX", (0, 0), (-1, -1), 0.75, border),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
    ]))
    return t


def build():
    doc = SimpleDocTemplate(
        "Preprocessing_and_Feature_Methods.pdf", pagesize=letter,
        topMargin=0.65 * inch, bottomMargin=0.65 * inch,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        title="Preprocessing & Feature Methods",
    )
    story = []

    story.append(Paragraph("DATA PREP REFERENCE", styles["Eyebrow"]))
    story.append(Paragraph("Preprocessing &amp; Feature Methods", styles["H1Custom"]))
    story.append(Paragraph(
        "What was actually done to turn seven raw collector CSVs into a model-ready table — "
        "ALL_MERGED_FINAL.csv &#8594; ALL_MERGED_PREPROCESSED_V3.csv.", styles["Dek"]))

    stat_data = [["Rows", "Columns", "Engineered features", "Runs (groups)"],
                 ["42,923", "28 → 122", "34", "216"]]
    t = Table(stat_data, colWidths=[1.6 * inch] * 4)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, 1), "Courier-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8), ("FONTSIZE", (0, 1), (-1, 1), 11),
        ("TEXTCOLOR", (0, 0), (-1, 0), INK_SOFT), ("TEXTCOLOR", (0, 1), (-1, 1), ACCENT),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BOX", (0, 0), (-1, -1), 0.75, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t)
    story.append(Spacer(1, 6))

    story.append(Paragraph("Preprocessing", styles["H2Custom"]))
    story.append(Paragraph(
        "Six methods, applied in this order, each guarding against a specific way the data "
        "could mislead a model.", styles["H2Sub"]))

    story.append(method_row(
        "Dtype &amp; range validation", "pd.to_numeric",
        "Every numeric column is coerced with errors='coerce' so a malformed cell surfaces as "
        "a countable NaN instead of silently sitting in the column as text; every percent "
        "column is checked against [0, 100]. Result: 0 coercion failures, 0 out-of-range "
        "values across the merged file."))

    story.append(method_row(
        "Missing-GPU handling", "has_gpu flag + sentinel",
        "<b>Mac collector runs never recorded gpu_percent</b> — no sensor exists there. A "
        "binary has_gpu column flags the platform; the metric itself is left as NaN through "
        "the whole pipeline and only swapped for a -999 sentinel at model-fit time."))
    story.append(callout(
        "<b>Not filled with 0.</b> A zero would claim \"measured, and idle\" for a signal "
        "that was never sampled. A sentinel far outside any real value can't be mistaken for "
        "one — tested directly against fillna(0): the accuracy difference (0.005) was smaller "
        "than ordinary fold-to-fold noise, so this is a data-integrity choice, not a "
        "performance one."))
    story.append(Spacer(1, 4))

    story.append(method_row(
        "Identifier segregation", "run_id, workload_id, …",
        "run_id, experiment_id, workload_id, and timestamp ride along for traceability but "
        "are excluded from every feature set — a model that learned from workload_id would "
        "be reading the label off a string like \"W-disk_intensive-r1-low\", not the sensor "
        "data."))

    story.append(method_row(
        "Categorical encoding", "ordinal + label map",
        "intensity (low/medium/high) is integer-mapped 0-2, preserving its real order. "
        "workload_type, the target, gets its own integer map across all 8 classes, saved to "
        "preprocess_metadata.json so it's reversible later."))

    story.append(method_row(
        "Group-aware split", "GroupShuffleSplit",
        "Each run_id is ~800 samples taken every 0.5s from one continuous recording — "
        "consecutive rows are near-duplicates. Splitting by row instead of by run lets a "
        "model train on part of a run and get \"tested\" on the rest of the same run. Every "
        "split here keeps a run entirely on one side, checked with an assertion, not "
        "assumed."))

    story.append(method_row(
        "Feature scaling", "StandardScaler, train-fit only",
        "Fit on the train split, applied to both — no test-set statistic leaks into the "
        "scaler. gpu_percent and its engineered variants are scaled separately, using only "
        "the non-NaN (Windows) train rows, so Mac's missing values stay missing after "
        "scaling instead of becoming a fabricated 0."))

    story.append(Paragraph("Feature Engineering", styles["H2Custom"]))
    story.append(Paragraph(
        "34 columns derived per run_id, causal only — each uses the current and earlier "
        "samples of its own run, nothing from another run or from the future.", styles["H2Sub"]))

    story.append(method_row(
        "Rolling mean &amp; std", "window = 5 samples (~2.5s)",
        "Smooths and measures short-term variability for 10 metrics (cpu_percent, "
        "memory_percent, gpu_percent, disk/network throughput, load_1m). A workload can "
        "average the same as another but look completely different in how much it wobbles."))

    story.append(method_row(
        "First-difference delta", ".diff()",
        "Sample-to-sample change for the same 10 metrics — captures rate of change directly, "
        "which distinguishes e.g. a sudden spike from a slow ramp at the same peak value."))

    story.append(method_row(
        "Rolling range", "rolling max − rolling min",
        "Applied to 4 burst-sensitive metrics (cpu_percent, gpu_percent, network rx/tx) — "
        "targets exactly the signal a workload like bursty is defined by: the same average "
        "load, but a much harder spike."))

    story.append(callout(
        "7 of the top-10 most predictive features in the trained model are from this step, "
        "not raw instantaneous readings — direct evidence the engineering earns its place "
        "rather than padding the column count.",
        bg=WIN_SOFT, border=colors.HexColor("#B9E0C7"), mark="&#10003;", mark_color="#2F7D4F"))

    story.append(Paragraph(
        "# per-run_id, causal — no future leakage, no cross-run leakage<br/>"
        "grouped = df.groupby('run_id', sort=False)<br/>"
        "roll_mean = grouped[col].transform(lambda s: s.rolling(5, min_periods=1).mean())<br/>"
        "delta     = grouped[col].transform(lambda s: s.diff()).fillna(0)",
        styles["CodeBlock"]))

    lib_data = [["pandas", "numpy", "scikit-learn\nGroupShuffleSplit", "scikit-learn\nStandardScaler", "json\n(stdlib)"]]
    t = Table(lib_data, colWidths=[1.3 * inch] * 5)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TEXTCOLOR", (0, 0), (-1, -1), ACCENT), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#DFF0EE")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#B9DEDA")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(Spacer(1, 6))
    story.append(t)

    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Pipeline: preprocess.py  |  Output: ALL_MERGED_PREPROCESSED_V3.csv  |  "
        "Metadata: preprocess_metadata.json",
        ParagraphStyle("Footer", parent=styles["Normal"], fontName="Helvetica-Oblique",
                       fontSize=8.5, textColor=INK_SOFT)))

    doc.build(story)
    print("Saved: Preprocessing_and_Feature_Methods.pdf")


if __name__ == "__main__":
    build()
