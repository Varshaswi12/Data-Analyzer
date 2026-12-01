import os
import re
import math
from datetime import datetime
from typing import List, Dict, Optional
import numpy as np
from bson import ObjectId

try:
    from google import genai
except ImportError:
    genai = None

TABULAR_EXTS = {"csv", "tsv", "xlsx", "xls", "parquet"}
EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
_EMBEDDING_DISABLED = False


def _get_genai_client():
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if genai and api_key:
        return genai.Client(api_key=api_key)
    return None


def _embed_texts(texts: List[str]) -> List[Optional[List[float]]]:
    """Generates dense vector embeddings in batches via Google GenAI."""
    global _EMBEDDING_DISABLED
    if not texts or _EMBEDDING_DISABLED:
        return [None] * len(texts)

    client = _get_genai_client()
    if not client:
        return [None] * len(texts)

    embeddings: List[Optional[List[float]]] = []
    batch_size = 100
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        try:
            res = client.models.embed_content(
                model=EMBED_MODEL,
                contents=batch,
            )
            for emb in res.embeddings:
                embeddings.append(list(emb.values))
        except Exception as e:
            print(f"[RAG Embedding Warning] Falling back to lexical scoring ({EMBED_MODEL}): {e}")
            _EMBEDDING_DISABLED = True
            embeddings.extend([None] * (len(texts) - len(embeddings)))
            break
    return embeddings


def _split_text_with_overlap(text: str, chunk_size: int = 1600, overlap: int = 250) -> List[str]:
    """Splits long text along paragraph/sentence boundaries with overlap."""
    clean = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]

    chunks = []
    start = 0
    while start < len(clean):
        end = min(start + chunk_size, len(clean))
        if end < len(clean):
            split_pos = clean.rfind("\n\n", start + int(chunk_size * 0.5), end)
            if split_pos == -1:
                split_pos = clean.rfind(". ", start + int(chunk_size * 0.5), end)
            if split_pos != -1:
                end = split_pos + 1
        piece = clean[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(clean):
            break
        start = max(end - overlap, start + 1)
    return chunks


def _build_structured_chunks(file_doc: dict) -> List[dict]:
    """Creates page-aware or cell-aware chunks preserving source metadata."""
    file_id = file_doc["_id"]
    name = file_doc.get("originalName", "Document")
    ext = (file_doc.get("extension") or name.split(".")[-1]).lower()

    if ext in TABULAR_EXTS:
        return []

    raw_chunks = []
    pages = file_doc.get("pages") or []

    # 1. Page-level chunking (PDFs / multi-page docs)
    if pages and isinstance(pages, list):
        for idx, p in enumerate(pages):
            if isinstance(p, dict):
                p_num = p.get("page") or p.get("pageNumber") or (idx + 1)
                p_text = p.get("text") or p.get("content") or ""
            else:
                p_num = idx + 1
                p_text = str(p)

            for sub_idx, piece in enumerate(_split_text_with_overlap(p_text)):
                raw_chunks.append({
                    "pageNumber": int(p_num),
                    "locationLabel": f"p. {p_num}",
                    "text": piece,
                })

    # 2. Fallback to full extractedText (DOCX, IPYNB, PY, MD, TXT)
    if not raw_chunks:
        full_text = file_doc.get("extractedText") or ""
        # Detect Jupyter Notebook cells if formatted with cell markers
        cell_blocks = re.split(r"(?=\n?###\s*Cell\s*\d+|# In\[\d*\]:)", full_text)
        if len(cell_blocks) > 1 and ext == "ipynb":
            for c_idx, block in enumerate(cell_blocks):
                for piece in _split_text_with_overlap(block):
                    raw_chunks.append({
                        "pageNumber": None,
                        "locationLabel": f"Cell {c_idx + 1}",
                        "text": piece,
                    })
        else:
            for s_idx, piece in enumerate(_split_text_with_overlap(full_text)):
                raw_chunks.append({
                    "pageNumber": None,
                    "locationLabel": f"Part {s_idx + 1}",
                    "text": piece,
                })

    return [
        {
            "fileId": file_id,
            "fileIdStr": str(file_id),
            "originalName": name,
            "extension": ext,
            "chunkIndex": i,
            "pageNumber": item["pageNumber"],
            "locationLabel": item["locationLabel"],
            "text": item["text"],
            "createdAt": datetime.utcnow(),
        }
        for i, item in enumerate(raw_chunks)
    ]


def index_document_chunks(db, file_doc: dict) -> int:
    """Indexes (or re-indexes) a document into db.document_chunks."""
    file_id = file_doc["_id"]
    chunks = _build_structured_chunks(file_doc)
    db.document_chunks.delete_many({"fileId": file_id})

    if not chunks:
        return 0

    vectors = _embed_texts([c["text"] for c in chunks])
    for chunk, vec in zip(chunks, vectors):
        chunk["embedding"] = vec

    db.document_chunks.insert_many(chunks)
    return len(chunks)


def ensure_files_indexed(db, files: List[dict]) -> int:
    """Ensures all target files (or unindexed library files) have chunks in MongoDB."""
    total_indexed = 0
    for f in files:
        ext = (f.get("extension") or f.get("originalName", "").split(".")[-1]).lower()
        if ext in TABULAR_EXTS or not (f.get("extractedText") or "").strip():
            continue
        # Re-index if missing OR if previously saved with null embeddings
        valid_count = db.document_chunks.count_documents({
            "fileId": f["_id"],
            "embedding": {"$ne": None},
        })
        if valid_count == 0 and not _EMBEDDING_DISABLED:
            total_indexed += index_document_chunks(db, f)
        elif db.document_chunks.count_documents({"fileId": f["_id"]}) == 0:
            total_indexed += index_document_chunks(db, f)
    return total_indexed


def _lexical_score(query_tokens: set, text: str) -> float:
    if not query_tokens or not text:
        return 0.0
    doc_tokens = set(re.findall(r"[a-zA-Z0-9_.-]{2,}", text.lower()))
    if not doc_tokens:
        return 0.0
    overlap = len(query_tokens & doc_tokens)
    return overlap / math.sqrt(len(query_tokens) * len(doc_tokens) + 1e-6)


def retrieve_relevant_chunks(
    db,
    query: str,
    file_ids: Optional[List[str]] = None,
    top_k: int = 8,
    per_file_cap: int = 4,
) -> Dict:
    """
    Hybrid retrieval (Vector Cosine Similarity + Lexical Overlap) with per-file balancing.
    If file_ids is empty, searches across ALL non-tabular documents in the MongoDB library.
    """
    mongo_filter = {}
    if file_ids:
        valid_oids = [ObjectId(fid) for fid in file_ids if ObjectId.is_valid(str(fid))]
        if valid_oids:
            mongo_filter["fileId"] = {"$in": valid_oids}
    else:
        # Index any unindexed library documents on demand
        all_docs = list(db.files.find({}, {"data": 0}).sort("createdAt", -1).limit(50))
        ensure_files_indexed(db, all_docs)

    candidates = list(db.document_chunks.find(mongo_filter))
    if not candidates:
        return {"chunks": [], "totalSearched": 0, "uniqueFiles": 0}

    query_vecs = _embed_texts([query])
    q_vec = np.array(query_vecs[0], dtype=np.float32) if query_vecs and query_vecs[0] else None
    q_norm = float(np.linalg.norm(q_vec)) if q_vec is not None else 0.0
    query_tokens = set(re.findall(r"[a-zA-Z0-9_.-]{2,}", query.lower()))

    scored = []
    for c in candidates:
        lex = _lexical_score(query_tokens, c.get("text", ""))
        vec_sim = 0.0
        emb = c.get("embedding")
        if q_vec is not None and q_norm > 0 and emb:
            c_vec = np.array(emb, dtype=np.float32)
            c_norm = float(np.linalg.norm(c_vec))
            if c_norm > 0:
                vec_sim = float(np.dot(q_vec, c_vec) / (q_norm * c_norm))

        # Hybrid score: 75% semantic vector + 25% exact keyword match
        final_score = (0.75 * vec_sim + 0.25 * lex) if (q_vec is not None and emb) else lex
        scored.append((final_score, c))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Balanced per-file selection so one long PDF doesn't drown out other files
    selected = []
    per_file_counts: Dict[str, int] = {}
    for score, chunk in scored:
        fid = chunk["fileIdStr"]
        if per_file_counts.get(fid, 0) >= per_file_cap:
            continue
        per_file_counts[fid] = per_file_counts.get(fid, 0) + 1
        chunk.pop("embedding", None)
        chunk["score"] = round(score, 4)
        selected.append(chunk)
        if len(selected) >= top_k:
            break

    unique_files = len({c["fileIdStr"] for c in candidates})
    return {
        "chunks": selected,
        "totalSearched": len(candidates),
        "uniqueFiles": unique_files,
    }