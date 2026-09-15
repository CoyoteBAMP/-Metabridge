import json
import queue as queue_module

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.deps import require_auth
from app import realtime

router = APIRouter()


@router.get("/events/stream")
async def stream(request: Request, current_user=Depends(require_auth)):
    q = realtime.subscribe(current_user.id)

    async def generator():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await run_in_threadpool(q.get, True, 15)
                except queue_module.Empty:
                    yield ": keep-alive\n\n"
                    continue
                yield f"event: {event['type']}\ndata: {json.dumps(event['data'], default=str)}\n\n"
        finally:
            realtime.unsubscribe(current_user.id, q)

    return StreamingResponse(generator(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    })
