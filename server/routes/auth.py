import os
import re
from datetime import datetime, timedelta
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Header, Depends
import bcrypt
import jwt
from ..db import get_db
from ..models import SignupRequest, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])

JWT_SECRET = os.getenv("JWT_SECRET", "filespace-workspace-secret-key-2026")
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_DAYS = 7


def _hash_password(password: str) -> str:
    # bcrypt hashes at most 72 UTF-8 bytes
    pw_bytes = password.encode("utf-8")[:72]
    return bcrypt.hashpw(pw_bytes, bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    try:
        pw_bytes = password.encode("utf-8")[:72]
        return bcrypt.checkpw(pw_bytes, password_hash.encode("utf-8"))
    except Exception:
        return False


def _create_token(user_id: str, email: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "exp": datetime.utcnow() + timedelta(days=TOKEN_EXPIRE_DAYS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _format_user(doc: dict) -> dict:
    name = (doc.get("name") or doc.get("email", "User")).strip()
    parts = [p[0].upper() for p in name.split() if p][:2]
    initials = "".join(parts) if parts else "U"
    return {
        "id": str(doc["_id"]),
        "name": name,
        "email": doc.get("email", ""),
        "initials": initials,
    }


def get_current_user_id(authorization: str = Header(default="")) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required. Please log in.")

    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid authentication token.")
        return user_id
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid authentication token.")


@router.post("/signup")
def signup(req: SignupRequest):
    name = req.name.strip()
    email = req.email.strip().lower()
    password = req.password

    if not name:
        raise HTTPException(status_code=400, detail="Full name is required.")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    db = get_db()
    if db.users.find_one({"email": email}):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    now = datetime.utcnow()
    user_doc = {
        "name": name,
        "email": email,
        "passwordHash": _hash_password(password),
        "createdAt": now,
        "updatedAt": now,
    }
    res = db.users.insert_one(user_doc)
    user_doc["_id"] = res.inserted_id

    token = _create_token(str(res.inserted_id), email)
    return {
        "success": True,
        "token": token,
        "user": _format_user(user_doc),
    }


@router.post("/login")
def login(req: LoginRequest):
    email = req.email.strip().lower()
    password = req.password

    if not email or not password:
        raise HTTPException(status_code=400, detail="Email and password are required.")

    db = get_db()
    user_doc = db.users.find_one({"email": email})
    if not user_doc or not _verify_password(password, user_doc.get("passwordHash", "")):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = _create_token(str(user_doc["_id"]), email)
    return {
        "success": True,
        "token": token,
        "user": _format_user(user_doc),
    }


@router.get("/me")
def get_current_user(user_id: str = Depends(get_current_user_id)):
    db = get_db()
    user_doc = db.users.find_one({"_id": ObjectId(user_id)})
    if not user_doc:
        raise HTTPException(status_code=401, detail="User not found.")
    return {"success": True, "user": _format_user(user_doc)}