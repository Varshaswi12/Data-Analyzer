from datetime import datetime
from bson import ObjectId
from fastapi import APIRouter, HTTPException
from ..db import get_db
from ..models import ChatRequest
from ..services.agent import run_document_agent

router = APIRouter(prefix="/api/chat", tags=["chat"])

def format_conversation_summary(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "_id": str(doc["_id"]),
        "title": doc.get("title", "Untitled Chat"),
        "createdAt": doc.get("createdAt"),
        "updatedAt": doc.get("updatedAt")
    }

def format_conversation_full(doc: dict) -> dict:
    messages = []
    for m in doc.get("messages", []):
        file_ids = [str(fid) for fid in m.get("fileIds", [])]
        messages.append({
            "role": m.get("role"),
            "content": m.get("content"),
            "fileIds": file_ids,
            "workflowMeta": m.get("workflowMeta", {}),
            "createdAt": m.get("createdAt")
        })

    return {
        "id": str(doc["_id"]),
        "_id": str(doc["_id"]),
        "title": doc.get("title", "Untitled Chat"),
        "messages": messages,
        "createdAt": doc.get("createdAt"),
        "updatedAt": doc.get("updatedAt")
    }

@router.get("/")
def list_conversations():
    try:
        db = get_db()
        cursor = db.conversations.find({}, {"title": 1, "updatedAt": 1, "createdAt": 1}).sort("updatedAt", -1).limit(20)
        conversations = [format_conversation_summary(doc) for doc in cursor]
        return {"success": True, "conversations": conversations}
    except Exception as e:
        return {"success": False, "conversations": [], "message": str(e)}

@router.get("/{conv_id}")
def get_conversation(conv_id: str):
    try:
        db = get_db()
        doc = db.conversations.find_one({"_id": ObjectId(conv_id)})
        if not doc:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"success": True, "conversation": format_conversation_full(doc)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/")
async def chat_with_agent(req: ChatRequest):
    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt is required.")

    db = get_db()

    # Load or create conversation
    conv_doc = None
    if req.conversationId:
        try:
            conv_doc = db.conversations.find_one({"_id": ObjectId(req.conversationId)})
        except Exception:
            conv_doc = None

    if not conv_doc:
        conv_doc = {
            "title": prompt[:60],
            "messages": [],
            "createdAt": datetime.utcnow(),
            "updatedAt": datetime.utcnow()
        }
        res = db.conversations.insert_one(conv_doc)
        conv_doc["_id"] = res.inserted_id

    # Load files for context
    files = []
    if req.fileIds:
        valid_ids = []
        for fid in req.fileIds:
            try:
                valid_ids.append(ObjectId(fid))
            except Exception:
                pass
        if valid_ids:
            cursor = db.files.find({"_id": {"$in": valid_ids}}, {"data": 0})
            files = list(cursor)
    else:
        cursor = db.files.find({}, {"data": 0}).sort("createdAt", -1).limit(5)
        files = list(cursor)

    # Run agent
    try:
        agent_output = run_document_agent(
            prompt=prompt,
            files=files,
            history=conv_doc.get("messages", [])
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to run AI agent: {str(e)}")

    now = datetime.utcnow()
    user_msg = {
        "role": "user",
        "content": prompt,
        "fileIds": [f["_id"] for f in files],
        "createdAt": now
    }

    assistant_msg = {
        "role": "assistant",
        "content": agent_output["response"],
        "fileIds": [f["_id"] for f in files],
        "workflowMeta": {
            "goal": agent_output["goal"],
            "plan": agent_output["plan"],
            "citations": agent_output["citations"],
            "exportFormat": agent_output["exportFormat"],
            "validated": agent_output["validated"]
        },
        "createdAt": now
    }

    conv_doc["messages"].append(user_msg)
    conv_doc["messages"].append(assistant_msg)
    conv_doc["updatedAt"] = now

    db.conversations.update_one(
        {"_id": conv_doc["_id"]},
        {
            "$set": {
                "messages": conv_doc["messages"],
                "updatedAt": now
            }
        }
    )

    return {
        "success": True,
        "reply": agent_output["response"],
        "meta": agent_output,
        "conversation": format_conversation_full(conv_doc)
    }
