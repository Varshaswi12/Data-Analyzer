import os
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, PyMongoError

load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017/filespace")
DATABASE_NAME = os.getenv("DB_NAME", "filespace")

client: MongoClient | None = None
db = None

def get_db():
    global client, db
    if db is None:
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
        db = client[DATABASE_NAME]
    return db

def check_db_connection() -> dict:
    try:
        database = get_db()
        client.admin.command("ping")
        return {
            "connected": True,
            "host": getattr(client, "HOST", "connected"),
            "name": DATABASE_NAME,
            "isAtlas": "mongodb+srv" in MONGODB_URI
        }
    except (ConnectionFailure, PyMongoError, Exception) as e:
        return {
            "connected": False,
            "error": str(e),
            "host": None,
            "name": DATABASE_NAME,
            "isAtlas": "mongodb+srv" in MONGODB_URI
        }
