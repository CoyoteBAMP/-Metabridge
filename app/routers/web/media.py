import mimetypes

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.deps import require_auth
from app.models.message import Message
from app.models.conversation import Conversation
from app.services import media_storage, whatsapp, telegram

router = APIRouter()


@router.get("/inbox/media/{message_id}")
def get_media(message_id: int, db: Session = Depends(get_db), current_user=Depends(require_auth)):
    message = (
        db.query(Message)
        .join(Conversation)
        .options(joinedload(Message.conversation).joinedload(Conversation.connected_account))
        .filter(Message.id == message_id)
        .first()
    )
    if not message:
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")

    account = message.conversation.connected_account
    if account.user_id != current_user.tenant_id:
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")

    content = message.content or {}
    mime_type = content.get("mime_type", "")

    cached = media_storage.inbound_cache_path(message.id, mime_type)
    if cached.exists():
        return FileResponse(cached, media_type=mimetypes.guess_type(str(cached))[0] or "application/octet-stream")

    data, content_type = _fetch_media(account, content)
    if data is None:
        raise HTTPException(status_code=404, detail="No se pudo obtener el archivo")

    media_storage.save_inbound(message.id, data, content_type or mime_type)
    return Response(content=data, media_type=content_type or mime_type or "application/octet-stream")


def _fetch_media(account, content: dict):
    platform = account.platform
    if platform == "whatsapp":
        media_id = content.get("media_id")
        if not media_id:
            return None, None
        media_url = whatsapp.get_media_url(account, media_id)
        if not media_url:
            return None, None
        return whatsapp.download_media(account, media_url)

    if platform == "telegram":
        file_id = content.get("file_id")
        if not file_id:
            return None, None
        return telegram.download_file(account.access_token, file_id)

    if platform in ("facebook", "instagram"):
        url = content.get("url")
        if not url:
            return None, None
        r = httpx.get(url, timeout=15)
        return r.content, r.headers.get("content-type")

    return None, None
