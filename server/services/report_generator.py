import io
import os
import re
from datetime import datetime
from typing import List, Dict, Any, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Image as RLImage,
    Table,
    TableStyle,
    HRFlowable,
)
from reportlab.lib.units import inch

GENERATED_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads", "generated")
os.makedirs(GENERATED_DIR, exist_ok=True)


def render_chart_to_png_bytes(chart: Dict[str, Any]) -> bytes:
    chart_type = (chart.get("type") or "bar").lower()
    title = chart.get("title") or "Chart"
    labels = [str(l) for l in (chart.get("labels") or [])]
    values = [float(v) for v in (chart.get("values") or [])]
    x_label = chart.get("x_label") or ""
    y_label = chart.get("y_label") or ""

    if not labels or not values or len(labels) != len(values):
        return b""

    palette = ["#172033", "#3b82f6", "#10b981", "#f59e0b", "#6366f1", "#ec4899", "#14b8a6", "#64748b"]
    fig, ax = plt.subplots(figsize=(6.4, 3.8), dpi=150)

    if chart_type == "pie":
        wedges, texts, autotexts = ax.pie(
            values,
            labels=labels,
            autopct="%1.1f%%",
            startangle=140,
            colors=palette[: len(values)],
            textprops={"fontsize": 8.5, "color": "#1e293b"},
        )
        for autotext in autotexts:
            autotext.set_color("white")
            autotext.set_fontweight("bold")
        ax.axis("equal")
    else:
        bars = ax.bar(labels, values, color=palette[: len(values)], width=0.52, edgecolor="#0f172a", linewidth=0.5)
        ax.set_ylabel(y_label, fontsize=9, color="#334155")
        if x_label:
            ax.set_xlabel(x_label, fontsize=9, color="#334155")
        ax.tick_params(axis="x", labelsize=8.5, rotation=15 if len(labels) > 4 else 0)
        ax.tick_params(axis="y", labelsize=8.5)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        for bar in bars:
            h = bar.get_height()
            ax.annotate(
                f"{h:g}",
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8,
                fontweight="bold",
                color="#172033",
            )

    ax.set_title(title, fontsize=11, fontweight="bold", color="#172033", pad=12)
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def generate_chart_images(charts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    import base64

    enriched = []
    for idx, chart in enumerate(charts):
        png_bytes = render_chart_to_png_bytes(chart)
        if png_bytes:
            b64 = base64.b64encode(png_bytes).decode("ascii")
            enriched.append({
                **chart,
                "id": chart.get("id") or f"chart_{idx + 1}",
                "imageBase64": f"data:image/png;base64,{b64}",
                "_pngBytes": png_bytes,
            })
    return enriched


def _sanitize_xml(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    return text


def _build_pdf_table(table_lines: List[str], cell_style: ParagraphStyle) -> Optional[Table]:
    rows = []
    for line in table_lines:
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
            continue
        rows.append([Paragraph(_sanitize_xml(c), cell_style) for c in cells])

    if not rows:
        return None

    col_count = max(len(r) for r in rows)
    for r in rows:
        while len(r) < col_count:
            r.append(Paragraph("", cell_style))

    avail_width = 6.7 * inch
    col_widths = [avail_width / col_count] * col_count
    tbl = Table(rows, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#172033")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return tbl


def build_pdf_report(
    title: str,
    markdown_text: str,
    enriched_charts: List[Dict[str, Any]],
    citations: List[str],
    db: Any,
) -> Dict[str, Any]:
    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        pdf_buffer,
        pagesize=A4,
        rightMargin=44,
        leftMargin=44,
        topMargin=44,
        bottomMargin=44,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=17,
        leading=21,
        textColor=colors.HexColor("#172033"),
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#64748b"),
        spaceAfter=14,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontSize=12.5,
        leading=16,
        textColor=colors.HexColor("#172033"),
        spaceBefore=12,
        spaceAfter=5,
    )
    h3_style = ParagraphStyle(
        "SectionH3",
        parent=styles["Heading3"],
        fontSize=11,
        leading=14.5,
        textColor=colors.HexColor("#1e293b"),
        spaceBefore=9,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["Normal"],
        fontSize=10,
        leading=14.5,
        textColor=colors.HexColor("#1e293b"),
        spaceAfter=6,
    )
    quote_style = ParagraphStyle(
        "ReportQuote",
        parent=body_style,
        leftIndent=14,
        rightIndent=10,
        backColor=colors.HexColor("#f1f5f9"),
        borderPadding=8,
        textColor=colors.HexColor("#0f172a"),
        spaceBefore=4,
        spaceAfter=8,
    )
    bullet_style = ParagraphStyle(
        "ReportBullet",
        parent=body_style,
        leftIndent=14,
        spaceAfter=4,
    )
    cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1e293b"),
    )

    chart_lookup = {ch.get("id"): ch for ch in enriched_charts if ch.get("id")}
    rendered_chart_ids = set()

    def append_chart_flowables(chart_obj: Dict[str, Any]):
        png_bytes = chart_obj.get("_pngBytes")
        if not png_bytes:
            return
        img = RLImage(io.BytesIO(png_bytes), width=5.6 * inch, height=3.3 * inch)
        story.append(Spacer(1, 6))
        story.append(img)
        story.append(Spacer(1, 10))

    story = []
    story.append(Paragraph(_sanitize_xml(title or "Document Analysis Report"), title_style))
    story.append(
        Paragraph(
            f"Generated by FileSpace AI Workspace • {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
            subtitle_style,
        )
    )

    lines = markdown_text.split("\n")
    idx = 0
    while idx < len(lines):
        stripped = lines[idx].strip()

        chart_match = re.match(r"^\[\[CHART:([^\]]+)\]\]$", stripped)
        if chart_match:
            cid = chart_match.group(1).strip()
            if cid in chart_lookup:
                append_chart_flowables(chart_lookup[cid])
                rendered_chart_ids.add(cid)
            idx += 1
            continue

        if stripped.startswith("|"):
            tbl_lines = []
            while idx < len(lines) and lines[idx].strip().startswith("|"):
                tbl_lines.append(lines[idx])
                idx += 1
            tbl = _build_pdf_table(tbl_lines, cell_style)
            if tbl:
                story.append(Spacer(1, 4))
                story.append(tbl)
                story.append(Spacer(1, 8))
            continue

        if stripped.startswith("> "):
            quote_lines = []
            while idx < len(lines) and lines[idx].strip().startswith("> "):
                quote_lines.append(lines[idx].strip()[2:])
                idx += 1
            story.append(Paragraph(_sanitize_xml(" ".join(quote_lines)), quote_style))
            continue

        if stripped in ("---", "***", "___"):
            story.append(Spacer(1, 4))
            story.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#cbd5e1")))
            story.append(Spacer(1, 6))
            idx += 1
            continue

        if not stripped:
            story.append(Spacer(1, 4))
            idx += 1
            continue

        if stripped.startswith("#### "):
            story.append(Paragraph(_sanitize_xml(stripped[5:]), h3_style))
        elif stripped.startswith("### "):
            story.append(Paragraph(_sanitize_xml(stripped[4:]), h2_style))
        elif stripped.startswith("## "):
            story.append(Paragraph(_sanitize_xml(stripped[3:]), h2_style))
        elif stripped.startswith("# "):
            story.append(Paragraph(_sanitize_xml(stripped[2:]), title_style))
        elif stripped.startswith("- ") or stripped.startswith("* "):
            story.append(Paragraph("• " + _sanitize_xml(stripped[2:]), bullet_style))
        elif re.match(r"^\d+\.\s+", stripped):
            story.append(Paragraph(_sanitize_xml(stripped), bullet_style))
        else:
            story.append(Paragraph(_sanitize_xml(stripped), body_style))

        idx += 1

    for ch in enriched_charts:
        if ch.get("id") not in rendered_chart_ids:
            append_chart_flowables(ch)

    if citations:
        story.append(Spacer(1, 8))
        story.append(Paragraph("Sources & Citations", h2_style))
        for cite in citations:
            story.append(Paragraph("• " + _sanitize_xml(cite), bullet_style))

    doc.build(story)
    pdf_bytes = pdf_buffer.getvalue()

    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (title or "Report"))[:45].strip("_") or "Report"
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    file_name = f"{safe_slug}_{timestamp}.pdf"
    disk_path = os.path.join(GENERATED_DIR, file_name)

    with open(disk_path, "wb") as f:
        f.write(pdf_bytes)

    file_doc = {
        "originalName": file_name,
        "extension": "pdf",
        "mimeType": "application/pdf",
        "size": len(pdf_bytes),
        "filePath": disk_path,
        "data": pdf_bytes,
        "extractedText": markdown_text,
        "pages": [{"pageNumber": 1, "label": "Generated Report", "text": markdown_text, "tables": []}],
        "pageCount": 1,
        "extractionStatus": "completed",
        "createdAt": datetime.utcnow(),
    }
    res = db.files.insert_one(file_doc)
    file_id = str(res.inserted_id)

    return {
        "fileId": file_id,
        "fileName": file_name,
        "size": len(pdf_bytes),
        "downloadUrl": f"/api/files/{file_id}/download",
    }