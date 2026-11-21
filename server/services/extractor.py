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
    
    # Also extract tables if present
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

def extract_spreadsheet(buffer: bytes, ext: str) -> Dict[str, Any]:
    bio = io.BytesIO(buffer)
    pages: List[Dict[str, Any]] = []
    text_chunks: List[str] = []

    if ext == "csv":
        df = pd.read_csv(bio)
        summary = f"Columns: {list(df.columns)}\nRows: {len(df)}\nSample:\n{df.head(5).to_markdown()}"
        pages.append({"pageNumber": 1, "label": "Sheet1", "text": summary, "tables": []})
        text_chunks.append(summary)
    elif ext == "tsv":
        df = pd.read_csv(bio, sep="\t")
        summary = f"Columns: {list(df.columns)}\nRows: {len(df)}\nSample:\n{df.head(5).to_markdown()}"
        pages.append({"pageNumber": 1, "label": "Sheet1", "text": summary, "tables": []})
        text_chunks.append(summary)
    elif ext == "parquet":
        df = pd.read_parquet(bio)
        summary = f"Columns: {list(df.columns)}\nRows: {len(df)}\nSample:\n{df.head(5).to_markdown()}"
        pages.append({"pageNumber": 1, "label": "Dataset", "text": summary, "tables": []})
        text_chunks.append(summary)
    else:  # xlsx, xls
        excel = pd.ExcelFile(bio)
        for idx, sheet_name in enumerate(excel.sheet_names):
            df = pd.read_excel(excel, sheet_name=sheet_name)
            summary = f"[Sheet: {sheet_name}]\nColumns: {list(df.columns)}\nRows: {len(df)}\nSample:\n{df.head(5).to_markdown()}"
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
    except Exception as e:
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
