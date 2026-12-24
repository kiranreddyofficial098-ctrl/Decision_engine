from fastapi import APIRouter, HTTPException
from pymongo.errors import PyMongoError

from app.database.connection import get_database

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("")
def check_backend() -> dict[str, str]:
    """Check that the API can respond independently of MongoDB."""
    return {"status": "healthy"}


@router.get("/database", responses={503: {"description": "MongoDB unavailable"}})
def check_database() -> dict[str, str]:
    """Ping MongoDB without reading or changing business records."""
    try:
        db = get_database()
        db.command("ping")
    except (PyMongoError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="MongoDB unavailable") from exc
    return {"status": "healthy", "database": db.name, "connection": "successful"}
