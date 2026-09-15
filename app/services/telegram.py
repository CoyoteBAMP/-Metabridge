import mimetypes

import httpx

from app.services import media_storage

API_BASE = "https://api.telegram.org"


def _post_with_retry(url: str, timeout: int = 15, attempts: int = 3, **kwargs) -> httpx.Response:
    """Telegram a veces tarda o el arranque del servidor coincide con la red aún
    inestable (recién prendida la PC/el túnel); reintentamos timeouts/conexión
    caída en vez de fallar al primer intento."""
    last_error = None
    for attempt in range(attempts):
        try:
            return httpx.post(url, timeout=timeout, **kwargs)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            last_error = e
    raise last_error


def _raw_message_id(reply_to: str):
    """reply_to puede venir como platform_message_id crudo de Telegram ('123') o con
    el prefijo que usamos para mensajes entrantes ('tg_{chat_id}_123'); en ambos casos
    lo que la Bot API espera en reply_to_message_id es el número final."""
    if not reply_to:
        return None
    raw = reply_to.rsplit("_", 1)[-1]
    return int(raw) if raw.isdigit() else None


def send_text(account, chat_id: str, text: str, reply_to: str = None) -> dict:
    payload = {"chat_id": chat_id, "text": text}
    raw_reply_id = _raw_message_id(reply_to)
    if raw_reply_id:
        payload["reply_to_message_id"] = raw_reply_id
    r = _post_with_retry(f"{API_BASE}/bot{account.access_token}/sendMessage", json=payload)
    data = r.json()
    if not data.get("ok"):
        return {"error": {"message": data.get("description", "Error desconocido de Telegram")}}
    return {"message_id": str(data["result"]["message_id"])}


def _send_media(account, chat_id: str, field: str, method: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    """Si `url` apunta a un archivo servido por nosotros mismos (subida local), lo mandamos
    como multipart directo a Telegram en vez de darle la URL: pedirle a Telegram que la
    vaya a buscar por su cuenta a través del túnel de ngrok es frágil (timeouts, límites
    de la cuenta gratuita) y produce errores como 'failed to get HTTP URL content' o
    'wrong type of the web page content'."""
    payload = {"chat_id": chat_id}
    if caption:
        payload["caption"] = caption
    raw_reply_id = _raw_message_id(reply_to)
    if raw_reply_id:
        payload["reply_to_message_id"] = raw_reply_id

    local_path = media_storage.local_path_for_url(url)
    if local_path:
        content_type = mimetypes.guess_type(local_path.name)[0] or "application/octet-stream"
        files = {field: (local_path.name, local_path.read_bytes(), content_type)}
        r = _post_with_retry(f"{API_BASE}/bot{account.access_token}/{method}", data=payload, files=files)
    else:
        payload[field] = url
        r = _post_with_retry(f"{API_BASE}/bot{account.access_token}/{method}", json=payload)
    data = r.json()
    if not data.get("ok"):
        return {"error": {"message": data.get("description", "Error desconocido de Telegram")}}
    return {"message_id": str(data["result"]["message_id"])}


def send_photo(account, chat_id: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    return _send_media(account, chat_id, "photo", "sendPhoto", url, caption, reply_to)


def send_video(account, chat_id: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    return _send_media(account, chat_id, "video", "sendVideo", url, caption, reply_to)


def send_audio(account, chat_id: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    return _send_media(account, chat_id, "audio", "sendAudio", url, caption, reply_to)


def get_file(bot_token: str, file_id: str) -> str:
    r = httpx.get(f"{API_BASE}/bot{bot_token}/getFile", params={"file_id": file_id}, timeout=15)
    data = r.json()
    if not data.get("ok"):
        return None
    return data["result"]["file_path"]


def file_download_url(bot_token: str, file_path: str) -> str:
    return f"{API_BASE}/file/bot{bot_token}/{file_path}"


def download_file(bot_token: str, file_id: str) -> tuple[bytes, str]:
    file_path = get_file(bot_token, file_id)
    if not file_path:
        return None, None
    r = httpx.get(file_download_url(bot_token, file_path), timeout=15)
    return r.content, r.headers.get("content-type", "application/octet-stream")


def get_me(bot_token: str) -> dict:
    r = httpx.get(f"{API_BASE}/bot{bot_token}/getMe", timeout=15)
    return r.json()


def set_webhook(bot_token: str, url: str, secret: str) -> dict:
    r = httpx.post(
        f"{API_BASE}/bot{bot_token}/setWebhook",
        json={"url": url, "secret_token": secret},
        timeout=15,
    )
    return r.json()
