import os
import math
import time
import random
import asyncio
from datetime import datetime
from bson import ObjectId, Binary
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Header, Query
from fastapi.responses import Response, FileResponse
import jwt
from ..db import get_db
from ..services.extractor import extract_document
from ..services.rag import index_document_chunks
from .auth import get_current_user_id, JWT_SECRET, JWT_ALGORITHM

router = APIRouter(prefix="/api/files", tags=["files"])

UPLOAD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../uploads"))
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {
    "pdf", "doc", "docx", "txt", "md", "rtf", "odt",
    "ipynb", "py", "r",
    "csv", "tsv", "xlsx", "xls", "json", "parquet", "xml"
}

def get_file_extension(filename: str) -> str:
    return filename.split(".")[-1].lower() if "." in filename else ""

def format_file_size(bytes_len: int) -> str:
    if bytes_len == 0:
        return "0 Bytes"
    k = 1024
    sizes = ["Bytes", "KB", "MB", "GB"]
    i = int(math.floor(math.log(bytes_len) / math.log(k)))
    return f"{round(bytes_len / math.pow(k, i), 1)} {sizes[i]}"

def format_file_doc(doc: dict) -> dict:
    created_at = doc.get("createdAt", datetime.utcnow())
    if isinstance(created_at, datetime):
        formatted_date = created_at.strftime("%b %d, %I:%M %p")
        iso_created = created_at.isoformat()
    else:
        formatted_date = str(created_at)
        iso_created = str(created_at)

    doc_id = str(doc["_id"])
    return {
        "id": doc_id,
        "_id": doc_id,
        "name": doc.get("originalName", ""),
        "type": doc.get("extension", ""),
        "size": doc.get("formattedSize", ""),
        "sizeBytes": doc.get("size", 0),
        "mimeType": doc.get("mimeType", "application/octet-stream"),
        "status": doc.get("status", "Ready for Agent"),
        "pageCount": doc.get("pageCount", 0),
        "indexedChunks": doc.get("indexedChunks", 0),
        "extractionStatus": doc.get("extractionStatus", "pending"),
        "createdAt": iso_created,
        "date": formatted_date
    }

def _resolve_download_user_id(authorization: str = Header(default=""), token: str = Query(default="")) -> str:
    raw_token = ""
    if authorization.startswith("Bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
    elif token:
        raw_token = token.strip()

    if not raw_token:
        raise HTTPException(status_code=401, detail="Authentication required.")

    try:
        payload = jwt.decode(raw_token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token.")
        return user_id
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token.")

@router.get("/")
def get_all_files(user_id: str = Depends(get_current_user_id)):
    try:
        db = get_db()
        cursor = db.files.find(
            {"userId": user_id},
            {"data": 0, "extractedText": 0, "pages": 0}
        ).sort("createdAt", -1)
        files = [format_file_doc(doc) for doc in cursor]
        return {
            "success": True,
            "count": len(files),
            "files": files
        }
    except Exception as e:
        return {
            "success": False,
            "count": 0,
            "files": [],
            "warning": f"MongoDB query error: {str(e)}"
        }

@router.post("/upload", status_code=201)
async def upload_files(
    files: list[UploadFile] = File(...),
    user_id: str = Depends(get_current_user_id)
):
    db = get_db()
    if not files:
        raise HTTPException(status_code=400, detail="No files provided for upload.")

    saved_files = []

    for uploaded_file in files:
        filename = uploaded_file.filename or "unknown"
        ext = get_file_extension(filename)
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid file type: .{ext}. Only document/dataset formats are allowed."
            )

        content = await uploaded_file.read()
        file_size = len(content)

        unique_suffix = f"{int(time.time() * 1000)}-{random.randint(100000, 999999)}"
        base_name = os.path.splitext(filename)[0]
        safe_stored_name = f"{base_name}-{unique_suffix}.{ext}"
        disk_path = os.path.join(UPLOAD_DIR, safe_stored_name)

        try:
            with open(disk_path, "wb") as f:
                f.write(content)
        except Exception as e:
            print(f"Could not save disk copy: {e}")

        try:
            extracted = await asyncio.to_thread(extract_document, content, filename, ext)
            extraction_data = {
                "extractedText": extracted.get("extractedText", ""),
                "pages": extracted.get("pages", []),
                "pageCount": extracted.get("pageCount", 0),
                "extractionStatus": "completed",
                "extractionError": None
            }
        except Exception as e:
            extraction_data = {
                "extractedText": "",
                "pages": [],
                "pageCount": 0,
                "extractionStatus": "failed",
                "extractionError": str(e)
            }

        now = datetime.utcnow()
        record = {
            "userId": user_id,
            "originalName": filename,
            "storedName": safe_stored_name,
            "extension": ext,
            "mimeType": uploaded_file.content_type or "application/octet-stream",
            "size": file_size,
            "formattedSize": format_file_size(file_size),
            "data": Binary(content) if file_size < 15 * 1024 * 1024 else None,
            "filePath": disk_path,
            "status": "Ready for Agent",
            "indexedChunks": 0,
            "createdAt": now,
            "updatedAt": now,
            **extraction_data
        }

        result = db.files.insert_one(record)
        record["_id"] = result.inserted_id

        try:
            chunk_count = await asyncio.to_thread(index_document_chunks, db, record)
            record["indexedChunks"] = chunk_count
            db.files.update_one(
                {"_id": record["_id"]},
                {"$set": {"indexedChunks": chunk_count}}
            )
            db.document_chunks.update_many(
                {"fileId": record["_id"]},
                {"$set": {"userId": user_id}}
            )
        except Exception as rag_err:
            print(f"[RAG Indexing Warning] Could not index {filename}: {rag_err}")

        saved_files.append(format_file_doc(record))

    return {
        "success": True,
        "message": f"Successfully saved, extracted, and indexed {len(saved_files)} file(s) to MongoDB!",
        "files": saved_files
    }

@router.get("/{file_id}/extracted")
def get_extracted_content(file_id: str, user_id: str = Depends(get_current_user_id)):
    db = get_db()
    try:
        doc = db.files.find_one(
            {"_id": ObjectId(file_id), "userId": user_id},
            {"originalName": 1, "extension": 1, "pageCount": 1, "indexedChunks": 1, "extractionStatus": 1, "extractionError": 1, "pages": 1, "extractedText": 1}
        )
        if not doc:
            raise HTTPException(status_code=404, detail="File not found")
        doc["_id"] = str(doc["_id"])
        return {"success": True, "file": doc}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{file_id}/download")
def download_file(file_id: str, user_id: str = Depends(_resolve_download_user_id)):
    db = get_db()
    try:
        doc = db.files.find_one({"_id": ObjectId(file_id), "userId": user_id})
        if not doc:
            raise HTTPException(status_code=404, detail="File not found")

        filename = doc.get("originalName", "download")
        mime_type = doc.get("mimeType", "application/octet-stream")

        if doc.get("data"):
            return Response(
                content=bytes(doc["data"]),
                media_type=mime_type,
                headers={"Content-Disposition": f'attachment; filename="{filename}"'}
            )
        elif doc.get("filePath") and os.path.exists(doc["filePath"]):
            return FileResponse(
                path=doc["filePath"],
                filename=filename,
                media_type=mime_type
            )
        else:
            raise HTTPException(status_code=404, detail="File content not found.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/{file_id}")
def delete_file(file_id: str, user_id: str = Depends(get_current_user_id)):
    db = get_db()
    try:
        oid = ObjectId(file_id)
        doc = db.files.find_one({"_id": oid, "userId": user_id})
        if not doc:
            raise HTTPException(status_code=404, detail="File not found")

        if doc.get("filePath") and os.path.exists(doc["filePath"]):
            try:
                os.remove(doc["filePath"])
            except Exception:
                pass

        db.files.delete_one({"_id": oid, "userId": user_id})
        db.document_chunks.delete_many({"fileId": oid})
        return {
            "success": True,
            "message": f"File '{doc.get('originalName')}' and its indexed RAG chunks deleted from MongoDB."
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/")
def clear_all_files(user_id: str = Depends(get_current_user_id)):
    db = get_db()
    try:
        docs = list(db.files.find({"userId": user_id}))
        file_ids = [doc["_id"] for doc in docs]
        for doc in docs:
            if doc.get("filePath") and os.path.exists(doc["filePath"]):
                try:
                    os.remove(doc["filePath"])
                except Exception:
                    pass

        db.files.delete_many({"userId": user_id})
        if file_ids:
            db.document_chunks.delete_many({"fileId": {"$in": file_ids}})
        return {
            "success": True,
            "message": "All files and indexed RAG chunks cleared from MongoDB."
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))