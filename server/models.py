from typing import List, Optional, Any
from pydantic import BaseModel, Field
from datetime import datetime

class PageAnchor(BaseModel):
    pageNumber: int
    label: str = ""
    text: str = ""
    tables: List[Any] = []

class WorkflowMeta(BaseModel):
    goal: str = ""
    plan: List[str] = []
    citations: List[str] = []
    exportFormat: str = "none"
    validated: bool = False

class Message(BaseModel):
    role: str
    content: str
    fileIds: List[str] = []
    workflowMeta: Optional[WorkflowMeta] = None
    createdAt: Optional[datetime] = None

class ChatRequest(BaseModel):
    prompt: str
    conversationId: Optional[str] = None
    fileIds: List[str] = []
