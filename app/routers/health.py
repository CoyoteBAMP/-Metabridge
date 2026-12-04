"""GET /health: para saber rápido si el servidor y la base de datos responden.

No requiere autenticación y no expone datos de usuarios, así que lo puede
consultar un monitor externo o el balanceador.
"""
import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import tasks
from app.database import SessionLocal

logger = logging.getLogger(__name__)
router = APIRouter()


def _check_database(session_factory=None) -> bool:
    db = (session_factory or SessionLocal)()
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("[health] la base de datos no responde")
        return False
    finally:
        db.close()


@router.get("/health")
def health():
    db_ok = _check_database()
    body = {
        "status": "ok" if db_ok else "error",
        "database": "ok" if db_ok else "error",
        "webhook_queue": tasks.queue_size(),
    }
    return JSONResponse(body, status_code=200 if db_ok else 503)
