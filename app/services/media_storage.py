import mimetypes
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import APP_URL

UPLOAD_ROOT = Path("static/uploads")
OUTBOUND_DIR = UPLOAD_ROOT / "out"
INBOUND_DIR = UPLOAD_ROOT / "in"

ALLOWED_PREFIXES = ("image/", "video/", "audio/")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def guess_type(content_type: str) -> str:
    if content_type.startswith("image/"):
        return "image"
    if content_type.startswith("video/"):
        return "video"
    if content_type.startswith("audio/"):
        return "audio"
    return "document"


def save_upload(upload: UploadFile) -> tuple[str, str]:
    content_type = upload.content_type or "application/octet-stream"
    if not content_type.startswith(ALLOWED_PREFIXES):
        raise HTTPException(status_code=400, detail=f"Tipo de archivo no soportado: {content_type}")

    OUTBOUND_DIR.mkdir(parents=True, exist_ok=True)

    ext = mimetypes.guess_extension(content_type) or Path(upload.filename or "").suffix or ""
    filename = f"{uuid.uuid4().hex}{ext}"
    dest = OUTBOUND_DIR / filename

    size = 0
    with dest.open("wb") as f:
        while chunk := upload.file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                f.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail="El archivo supera el tamaño máximo permitido (20MB).")
            f.write(chunk)

    public_url = f"{str(APP_URL).rstrip('/')}/static/uploads/out/{filename}"
    return public_url, str(dest)


def local_path_for_url(url: str) -> Path | None:
    """Si `url` apunta a un archivo servido por este mismo backend (/static/uploads/...),
    retorna la ruta local para leerlo directo en vez de re-descargarlo por HTTP."""
    marker = "/static/uploads/"
    idx = url.find(marker)
    if idx == -1:
        return None
    rel = url[idx + len(marker):]
    path = UPLOAD_ROOT / rel
    return path if path.is_file() else None


def inbound_cache_path(message_id: int, content_type: str = "") -> Path:
    ext = mimetypes.guess_extension(content_type) if content_type else None
    existing = list(INBOUND_DIR.glob(f"{message_id}.*"))
    if existing:
        return existing[0]
    return INBOUND_DIR / f"{message_id}{ext or ''}"


def save_inbound(message_id: int, content: bytes, content_type: str) -> Path:
    INBOUND_DIR.mkdir(parents=True, exist_ok=True)
    path = inbound_cache_path(message_id, content_type)
    path.write_bytes(content)
    return path
