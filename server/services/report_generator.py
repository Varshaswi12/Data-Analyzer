import os
import re
import io
import time
import base64
import random
from datetime import datetime
from typing import List, Dict, Any, Optional

import matplotlib
matplotlib.use("Agg")  # Non-GUI backend for servers
import matplotlib.pyplot as plt

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle, HRFlowable
)

UPLOAD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../uploads"))
os.makedirs(UPLOAD_DIR, exist_ok=True)


def render_chart_to_png_bytes(chart: Dict[str, Any]) -> Optional[bytes]:
    """Renders a single pie or bar chart dictionary to PNG bytes."""
    chart_type = str(chart.get("type", "bar")).lower()
    title = str(chart.get("title", "Data Chart"))
    labels = [str(x) for x in chart.get("labels", [])]
    raw_values = chart.get("values", [])

    if not labels or not raw_values or len(labels) != len(raw_values):
        return None

    try:
        values = [float(v) for v in raw_values]
    except (ValueError, TypeError):
        return None

    fig, ax = plt.subplots(figsize=(6.5, 4.0), dpi=150)
    palette = ["#4F46E5", "#0EA5E9", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6", "#EC4899"]

    if chart_type == "pie":
        wedges, texts, autotexts = ax.pie(
            values,
            labels=labels,
            autopct="%1.1f%%",
            startangle=140,
            colors=palette[: len(values)],
            textprops={"fontsize": 9},
        )
        for at in autotexts:
            at.set_color("white")
            at.set_fontweight("bold")
        ax.axis("equal")
    else:
        bars = ax.bar(labels, values, color=palette[: len(values)], width=0.55)
        ax.set_ylabel(str(chart.get("yLabel", "Value")), fontsize=9)
        ax.grid(axis="y", linestyle="--", alpha=0.4)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        plt.xticks(rotation=20, ha="right", fontsize=8.5)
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
            )

    ax.set_title(title, fontsize=11, fontweight="bold", pad=12)
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def generate_chart_images(charts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Enriches chart objects with base64 PNG strings for frontend preview and raw bytes for PDF."""
    enriched = []
    for idx, c in enumerate(charts):
        png_bytes = render_chart_to_png_bytes(c)
        if png_bytes:
            enriched.append({
                "id": f"chart-{idx + 1}",
                "type": c.get("type", "bar"),
                "title": c.get("title", f"Chart {idx + 1}"),
                "labels": c.get("labels", []),
                "values": c.get("values", []),
                "imageBase64": f"data:image/png;base64,{base64.b64encode(png_bytes).decode('utf-8')}",
                "_pngBytes": png_bytes,
            })
    return enriched


def _clean_inline_markdown(text: str) -> str:
    """Converts basic Markdown bold/italic/code into ReportLab XML tags."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
    text = re.sub(r"`(.+?)`", r"<font name='Courier'>\1</font>", text)
    return text


def build_pdf_report(
    title: str,
    markdown_text: str,
    enriched_charts: List[Dict[str, Any]],
    citations: List[str],
    db,
) -> Dict[str, Any]:
    """Builds a complete PDF with text, tables, and embedded charts, and saves it to MongoDB files."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=48,
        bottomMargin=42,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.HexColor("#1E1B4B"),
        spaceAfter=6,
    )
    h2_style = ParagraphStyle(
        "ReportH2",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=colors.HexColor("#312E81"),
        spaceBefore=12,
        spaceAfter=4,
    )
    h3_style = ParagraphStyle(
        "ReportH3",
        parent=styles["Heading3"],
        fontSize=11,
        textColor=colors.HexColor("#1F2937"),
        spaceBefore=8,
        spaceAfter=3,
    )
    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["BodyText"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#111827"),
        spaceAfter=5,
    )

    story = [
        Paragraph(_clean_inline_markdown(title), title_style),
        Paragraph(
            f"<font color='#6B7280' size='8'>Generated by Data Analyzer AI • {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}</font>",
            body_style,
        ),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#E5E7EB"), spaceAfter=12),
    ]

    # Parse Markdown lines (headings, bullets, tables, paragraphs)
    lines = markdown_text.splitlines()
    table_buffer = []

    def flush_table():
        if not table_buffer:
            return
        rows = []
        for raw_row in table_buffer:
            cells = [c.strip() for c in raw_row.strip("|").split("|")]
            if all(set(c) <= {"-", ":"} for c in cells):
                continue
            rows.append([Paragraph(_clean_inline_markdown(c), body_style) for c in cells])
        if rows:
            t = Table(rows, hAlign="LEFT")
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2FF")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1E1B4B")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]))
            story.append(Spacer(1, 6))
            story.append(t)
            story.append(Spacer(1, 8))
        table_buffer.clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            table_buffer.append(stripped)
            continue
        else:
            flush_table()

        if not stripped:
            story.append(Spacer(1, 4))
        elif stripped.startswith("### "):
            story.append(Paragraph(_clean_inline_markdown(stripped[4:]), h3_style))
        elif stripped.startswith("## "):
            story.append(Paragraph(_clean_inline_markdown(stripped[3:]), h2_style))
        elif stripped.startswith("# "):
            story.append(Paragraph(_clean_inline_markdown(stripped[2:]), title_style))
        elif stripped.startswith(("- ", "* ")):
            story.append(Paragraph(f"• {_clean_inline_markdown(stripped[2:])}", body_style))
        else:
            story.append(Paragraph(_clean_inline_markdown(stripped), body_style))

    flush_table()

    # Embed all generated charts
    if enriched_charts:
        story.append(Spacer(1, 10))
        story.append(Paragraph("Visual Analytics & Charts", h2_style))
        for ch in enriched_charts:
            png_bytes = ch.get("_pngBytes")
            if png_bytes:
                img = Image(io.BytesIO(png_bytes), width=450, height=275)
                story.append(img)
                story.append(Spacer(1, 10))

    if citations:
        story.append(Spacer(1, 8))
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#E5E7EB")))
        story.append(Paragraph(f"<font size='8' color='#4B5563'><b>Sources:</b> {', '.join(citations)}</font>", body_style))

    doc.build(story)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    # Save PDF to disk and MongoDB so /api/files/{id}/download works out of the box
    safe_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", title)[:40].strip("_") or "Analysis_Report"
    unique_suffix = f"{int(time.time() * 1000)}-{random.randint(1000, 9999)}"
    display_name = f"{safe_base}.pdf"
    stored_name = f"{safe_base}-{unique_suffix}.pdf"
    disk_path = os.path.join(UPLOAD_DIR, stored_name)

    with open(disk_path, "wb") as f:
        f.write(pdf_bytes)

    now = datetime.utcnow()
    from bson import Binary
    file_record = {
        "originalName": display_name,
        "storedName": stored_name,
        "extension": "pdf",
        "mimeType": "application/pdf",
        "size": len(pdf_bytes),
        "formattedSize": f"{round(len(pdf_bytes) / 1024, 1)} KB",
        "data": Binary(pdf_bytes),
        "filePath": disk_path,
        "status": "Generated Report",
        "extractionStatus": "completed",
        "extractedText": markdown_text,
        "createdAt": now,
        "updatedAt": now,
    }
    inserted = db.files.insert_one(file_record)
    file_id = str(inserted.inserted_id)

    return {
        "fileId": file_id,
        "fileName": display_name,
        "downloadUrl": f"/api/files/{file_id}/download",
    }