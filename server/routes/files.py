import os
import math
from datetime import datetime
from bson import ObjectId, Binary
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import Response, FileResponse
from ..db import get_db
from ..services.extractor import extract_document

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
        "extractionStatus": doc.get("extractionStatus", "pending"),
        "createdAt": iso_created,
        "date": formatted_date
    }

@router.get("/")
def get_all_files():
    try:
        db = get_db()
        cursor = db.files.find({}, {"data": 0, "extractedText": 0, "pages": 0}).sort("createdAt", -1)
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
async def upload_files(files: list[UploadFile] = File(...)):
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

        import time, random
        unique_suffix = f"{int(time.time() * 1000)}-{random.randint(100000, 999999)}"
        base_name = os.path.splitext(filename)[0]
        safe_stored_name = f"{base_name}-{unique_suffix}.{ext}"
        disk_path = os.path.join(UPLOAD_DIR, safe_stored_name)

        try:
            with open(disk_path, "wb") as f:
                f.write(content)
        except Exception as e:
            print(f"Could not save disk copy: {e}")

        # Text extraction
        try:
            extracted = extract_document(content, filename, ext)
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
        # Save to MongoDB
        record = {
            "originalName": filename,
            "storedName": safe_stored_name,
            "extension": ext,
            "mimeType": uploaded_file.content_type or "application/octet-stream",
            "size": file_size,
            "formattedSize": format_file_size(file_size),
            "data": Binary(content) if file_size < 15 * 1024 * 1024 else None,  # Keep under BSON limit
            "filePath": disk_path,
            "status": "Ready for Agent",
            "createdAt": now,
            "updatedAt": now,
            **extraction_data
        }

        result = db.files.insert_one(record)
        record["_id"] = result.inserted_id
        saved_files.append(format_file_doc(record))

    return {
        "success": True,
        "message": f"Successfully saved and extracted {len(saved_files)} file(s) to MongoDB!",
        "files": saved_files
    }

@router.get("/{file_id}/extracted")
def get_extracted_content(file_id: str):
    db = get_db()
    try:
        doc = db.files.find_one(
            {"_id": ObjectId(file_id)},
            {"originalName": 1, "extension": 1, "pageCount": 1, "extractionStatus": 1, "extractionError": 1, "pages": 1, "extractedText": 1}
        )
        if not doc:
            raise HTTPException(status_code=404, detail="File not found")
        doc["_id"] = str(doc["_id"])
        return {"success": True, "file": doc}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/{file_id}/download")
def download_file(file_id: str):
    db = get_db()
    try:
        doc = db.files.find_one({"_id": ObjectId(file_id)})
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/{file_id}")
def delete_file(file_id: str):
    db = get_db()
    try:
        doc = db.files.find_one({"_id": ObjectId(file_id)})
        if not doc:
            raise HTTPException(status_code=404, detail="File not found")

        if doc.get("filePath") and os.path.exists(doc["filePath"]):
            try:
                os.remove(doc["filePath"])
            except Exception:
                pass

        db.files.delete_one({"_id": ObjectId(file_id)})
        return {
            "success": True,
            "message": f"File '{doc.get('originalName')}' deleted from MongoDB."
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/")
def clear_all_files():
    db = get_db()
    try:
        docs = db.files.find({})
        for doc in docs:
            if doc.get("filePath") and os.path.exists(doc["filePath"]):
                try:
                    os.remove(doc["filePath"])
                except Exception:
                    pass

        db.files.delete_many({})
        return {
            "success": True,
            "message": "All files cleared from MongoDB."
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
