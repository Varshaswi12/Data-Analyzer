import io
import json
from typing import Dict, Any, List
import pandas as pd
from pypdf import PdfReader
from docx import Document


def extract_document(buffer: bytes, filename: str, extension: str) -> Dict[str, Any]:
    ext = (extension or filename.split(".")[-1]).lower()

    if not buffer:
        raise ValueError(f"Invalid or empty file buffer provided for {filename}")

    if ext == "pdf":
        return extract_pdf(buffer)
    elif ext in ["docx", "doc"]:
        return extract_docx(buffer)
    elif ext in ["csv", "tsv", "xlsx", "xls", "parquet"]:
        return extract_spreadsheet(buffer, ext)
    elif ext == "ipynb":
        return extract_notebook(buffer)
    else:
        return extract_plain_text(buffer)


def extract_pdf(buffer: bytes) -> Dict[str, Any]:
    reader = PdfReader(io.BytesIO(buffer))
    pages: List[Dict[str, Any]] = []

    for idx, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        page_num = idx + 1
        pages.append({
            "pageNumber": page_num,
            "label": f"Page {page_num}",
            "text": text,
            "tables": []
        })

    extracted_text = "\n\n".join(
        [f"[Page {p['pageNumber']}]\n{p['text']}" for p in pages if p["text"]]
    )

    return {
        "extractedText": extracted_text,
        "pages": pages,
        "pageCount": len(pages)
    }


def extract_docx(buffer: bytes) -> Dict[str, Any]:
    doc = Document(io.BytesIO(buffer))
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    table_texts = []
    for table in doc.tables:
        for row in table.rows:
            row_data = [cell.text.strip() for cell in row.cells]
            table_texts.append(" | ".join(row_data))

    full_text = "\n".join(paragraphs + (["\n--- Tables ---"] + table_texts if table_texts else []))

    pages = [{
        "pageNumber": 1,
        "label": "Document Body",
        "text": full_text,
        "tables": []
    }]

    return {
        "extractedText": full_text,
        "pages": pages,
        "pageCount": 1
    }


def _dataframe_to_rich_text(df: pd.DataFrame, sheet_label: str = "Sheet1") -> str:
    parts = [
        f"[{sheet_label}]",
        f"Columns ({len(df.columns)}): {list(df.columns)}",
        f"Total Rows: {len(df)}",
    ]

    # Summary statistics for numeric and categorical columns
    try:
        desc = df.describe(include="all").fillna("").to_string()
        parts.append(f"Summary Statistics:\n{desc}")
    except Exception:
        pass

    # Exact category counts for low-cardinality columns (used for pie/bar charts)
    for col in df.columns:
        try:
            if df[col].nunique(dropna=True) <= 20:
                vc = df[col].value_counts(dropna=False).to_dict()
                parts.append(f"Value Counts for '{col}': {vc}")
        except Exception:
            pass

    # Include full rows (up to 300 rows) in clean CSV format without needing 'tabulate'
    max_rows = 300
    if len(df) <= max_rows:
        parts.append(f"Full Dataset (CSV):\n{df.to_csv(index=False)}")
    else:
        parts.append(f"First {max_rows} Rows (CSV):\n{df.head(max_rows).to_csv(index=False)}")

    return "\n\n".join(parts)


def extract_spreadsheet(buffer: bytes, ext: str) -> Dict[str, Any]:
    bio = io.BytesIO(buffer)
    pages: List[Dict[str, Any]] = []
    text_chunks: List[str] = []

    if ext in ("csv", "tsv"):
        sep = "\t" if ext == "tsv" else ","
        try:
            df = pd.read_csv(bio, sep=sep)
        except UnicodeDecodeError:
            bio.seek(0)
            df = pd.read_csv(bio, sep=sep, encoding="latin-1")
        summary = _dataframe_to_rich_text(df, "Sheet: Sheet1")
        pages.append({"pageNumber": 1, "label": "Sheet1", "text": summary, "tables": []})
        text_chunks.append(summary)
    elif ext == "parquet":
        df = pd.read_parquet(bio)
        summary = _dataframe_to_rich_text(df, "Dataset")
        pages.append({"pageNumber": 1, "label": "Dataset", "text": summary, "tables": []})
        text_chunks.append(summary)
    else:  # xlsx, xls
        excel = pd.ExcelFile(bio)
        for idx, sheet_name in enumerate(excel.sheet_names):
            df = pd.read_excel(excel, sheet_name=sheet_name)
            summary = _dataframe_to_rich_text(df, f"Sheet: {sheet_name}")
            pages.append({"pageNumber": idx + 1, "label": sheet_name, "text": summary, "tables": []})
            text_chunks.append(summary)

    return {
        "extractedText": "\n\n".join(text_chunks),
        "pages": pages,
        "pageCount": len(pages)
    }


def extract_notebook(buffer: bytes) -> Dict[str, Any]:
    try:
        content = json.loads(buffer.decode("utf-8", errors="replace"))
        cells = content.get("cells", [])
        chunks = []
        for idx, cell in enumerate(cells):
            cell_type = cell.get("cell_type", "code")
            source = "".join(cell.get("source", []))
            chunks.append(f"[{cell_type.upper()} Cell {idx+1}]\n{source}")
        text = "\n\n".join(chunks)
    except Exception:
        text = buffer.decode("utf-8", errors="replace")

    return {
        "extractedText": text,
        "pages": [{"pageNumber": 1, "label": "Notebook", "text": text, "tables": []}],
        "pageCount": 1
    }


def extract_plain_text(buffer: bytes) -> Dict[str, Any]:
    text = buffer.decode("utf-8", errors="replace")
    return {
        "extractedText": text,
        "pages": [{"pageNumber": 1, "label": "Text", "text": text, "tables": []}],
        "pageCount": 1
    }