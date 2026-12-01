import os
import time
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .db import check_db_connection, get_db
from .routes.files import router as files_router
from .routes.chat import router as chat_router
from .routes.auth import router as auth_router

load_dotenv()

app = FastAPI(title="Data Analyzer API", version="1.0.0")

# CORS setup matching Express
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

start_time = time.time()

@app.get("/api/health")
def health_check():
    db_info = check_db_connection()
    return {
        "status": "ok",
        "uptime": round(time.time() - start_time, 2),
        "database": {
            "connected": db_info.get("connected", False),
            "state": "connected" if db_info.get("connected") else "disconnected",
            "host": db_info.get("host"),
            "name": db_info.get("name"),
            "isAtlas": db_info.get("isAtlas", False),
            "error": db_info.get("error")
        }
    }

app.include_router(auth_router)
app.include_router(files_router)
app.include_router(chat_router)

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", os.getenv("PORTT", 5000)))
    uvicorn.run("server.main:app", host="0.0.0.0", port=port, reload=True)