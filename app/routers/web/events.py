import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from app import database, realtime

router = APIRouter()


def _tenant_for_session(user_id) -> int | None:
    """Valida la sesión con una conexión que se abre y se cierra en el momento.

    Importante: este endpoint NO usa Depends(get_db)/require_auth. FastAPI cierra esas
    sesiones hasta que termina la respuesta, y una conexión SSE dura lo que la pestaña
    esté abierta: cada pestaña retenía una conexión del pool (5 + 10 por defecto) y con
    ~15 pestañas abiertas el resto del panel se quedaba esperando una conexión libre.
    """
    from app.models.user import User
    if not user_id:
        return None
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        return user.tenant_id if user else None
    finally:
        db.close()


@router.get("/events/stream")
async def stream(request: Request):
    tenant_id = await run_in_threadpool(_tenant_for_session, request.session.get("user_id"))
    if tenant_id is None:
        return Response(status_code=401)
    q = realtime.subscribe(tenant_id)

    async def generator():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"event: {event['type']}\ndata: {json.dumps(event['data'], default=str)}\n\n"
        finally:
            realtime.unsubscribe(tenant_id, q)

    return StreamingResponse(generator(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })
