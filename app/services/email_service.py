import email
import email.utils
import imaplib
import logging
import mimetypes
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Optional

import httpx

from app.services import media_storage

logger = logging.getLogger(__name__)

_SENT_FOLDER_CANDIDATES = [
    "[Gmail]/Sent Mail", "[Gmail]/Enviados", "Sent", "Sent Items", "INBOX.Sent", "Sent Messages",
]

_REPLY_HEADER_RE = re.compile(
    r"\r?\n\s*(El\s.{0,150}?escribi[oó]:|On\s.{0,150}?wrote:|-{3,}\s*Original Message\s*-{3,})",
    re.IGNORECASE | re.DOTALL,
)


def _smtp_send(account, msg: EmailMessage) -> None:
    creds = account.credentials or {}
    host = creds["smtp_host"]
    port = int(creds.get("smtp_port") or 465)
    if creds.get("use_ssl", True):
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            server.login(account.platform_account_id, creds["password"])
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            server.login(account.platform_account_id, creds["password"])
            server.send_message(msg)


def send_text(account, to_email: str, text: str, subject: str = "Mensaje") -> dict:
    try:
        msg = EmailMessage()
        msg["Message-ID"] = email.utils.make_msgid()
        msg["Subject"] = subject
        msg["From"] = account.platform_account_id
        msg["To"] = to_email
        msg.set_content(text)
        _smtp_send(account, msg)
        return {"message_id": msg["Message-ID"]}
    except Exception as e:
        return {"error": {"message": str(e)}}


def _send_media(account, to_email: str, url: str, caption: str, subject: str) -> dict:
    try:
        msg = EmailMessage()
        msg["Message-ID"] = email.utils.make_msgid()
        msg["Subject"] = subject
        msg["From"] = account.platform_account_id
        msg["To"] = to_email
        msg.set_content(caption or "")

        local_path = media_storage.local_path_for_url(url)
        if local_path:
            data = local_path.read_bytes()
            content_type = mimetypes.guess_type(local_path.name)[0] or "application/octet-stream"
            filename = local_path.name
        else:
            r = httpx.get(url, timeout=15)
            r.raise_for_status()
            data = r.content
            content_type = r.headers.get("content-type", "application/octet-stream")
            filename = url.rsplit("/", 1)[-1] or "adjunto"

        maintype, _, subtype = content_type.partition("/")
        msg.add_attachment(data, maintype=maintype or "application", subtype=subtype or "octet-stream", filename=filename)

        _smtp_send(account, msg)
        return {"message_id": msg["Message-ID"]}
    except Exception as e:
        return {"error": {"message": str(e)}}


def send_image(account, to_email: str, url: str, caption: str = None) -> dict:
    return _send_media(account, to_email, url, caption, subject="Imagen")


def send_video(account, to_email: str, url: str, caption: str = None) -> dict:
    return _send_media(account, to_email, url, caption, subject="Video")


def send_audio(account, to_email: str, url: str, caption: str = None) -> dict:
    return _send_media(account, to_email, url, caption, subject="Audio")


def poll_inbox(account) -> list:
    """Mensajes nuevos recibidos (INBOX) -> normalizados como inbound."""
    return _poll_folder(account, ["INBOX"], _normalize_inbound_email)


def poll_sent(account) -> list:
    """Mensajes enviados directo desde el cliente de correo (no desde Metabridge) ->
    normalizados como outbound. Los que sí se enviaron desde Metabridge también aparecen
    acá (el SMTP del proveedor los copia a Sent), pero ingest_message() los descarta como
    duplicados porque comparten el mismo Message-ID que ya se guardó al momento de enviar."""
    return _poll_folder(account, _SENT_FOLDER_CANDIDATES, _normalize_sent_email)


def _poll_folder(account, folder_candidates: list, normalize_fn) -> list:
    creds = account.credentials or {}
    results = []
    imap = None
    try:
        imap = imaplib.IMAP4_SSL(creds["imap_host"], int(creds.get("imap_port") or 993), timeout=15)
        imap.login(account.platform_account_id, creds["password"])

        is_sent_poll = folder_candidates is _SENT_FOLDER_CANDIDATES
        candidates = list(folder_candidates)
        detected = _find_special_use_folder(imap, "\\Sent") if is_sent_poll else None
        if detected:
            candidates.insert(0, detected)

        folder = None
        for name in candidates:
            status, _ = imap.select(f'"{name}"')
            if status == "OK":
                folder = name
                break
        if not folder:
            return results

        since = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%d-%b-%Y")
        status, data = imap.search(None, f"(SINCE {since})")
        if status != "OK":
            return results

        for num in data[0].split():
            status, msg_data = imap.fetch(num, "(RFC822)")
            if status != "OK" or not msg_data or not msg_data[0]:
                continue
            parsed = email.message_from_bytes(msg_data[0][1])
            normalized = normalize_fn(parsed, account)
            if normalized:
                results.append(normalized)
    except Exception as e:
        logger.error("[email_service] error consultando IMAP de la cuenta %s: %s", account.id, e)
    finally:
        if imap is not None:
            try:
                imap.logout()
            except Exception:
                pass
    return results


def _find_special_use_folder(imap, flag: str) -> Optional[str]:
    try:
        status, folders = imap.list()
        if status != "OK":
            return None
        for raw in folders:
            line = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
            if flag in line:
                match = re.search(r'"([^"]*)"$', line) or re.search(r"\s(\S+)$", line)
                if match:
                    return match.group(1)
    except Exception:
        pass
    return None


def _normalize_inbound_email(msg, account) -> Optional[dict]:
    from_name, from_addr = email.utils.parseaddr(msg.get("From", ""))
    if not from_addr or from_addr.lower() == (account.platform_account_id or "").lower():
        return None

    message_id = msg.get("Message-ID")
    if not message_id:
        return None

    return _normalize_email(msg, "inbound", from_addr, from_name, message_id)


def _normalize_sent_email(msg, account) -> Optional[dict]:
    to_name, to_addr = email.utils.parseaddr(msg.get("To", ""))
    if not to_addr:
        return None

    message_id = msg.get("Message-ID")
    if not message_id:
        return None

    return _normalize_email(msg, "outbound", to_addr, to_name, message_id)


def _normalize_email(msg, direction: str, contact_addr: str, contact_name: str, message_id: str) -> dict:
    text = _strip_quoted_reply(_extract_body(msg))
    attachments = _extract_attachments(msg)

    base = {
        "kind": "message",
        "direction": direction,
        "platform": "email",
        "from": contact_addr,
        "platform_msg_id": message_id,
        "timestamp": str(_parse_date(msg)),
        "contact_name": contact_name or None,
    }

    if attachments:
        attachment = attachments[0]
        media_type = media_storage.guess_type(attachment["content_type"])
        base.update({
            "type": media_type if media_type in ("image", "video", "audio") else "document",
            "content": {"filename": attachment["filename"], "mime_type": attachment["content_type"], "caption": text or None},
            "_attachment_data": attachment["data"],
            "_attachment_content_type": attachment["content_type"],
        })
    else:
        base.update({"type": "text", "content": {"text": text, "subject": msg.get("Subject", "")}})

    return base


def _extract_attachments(msg) -> list:
    """Partes del correo con Content-Disposition: attachment (o con filename) que sean
    imagen/video/audio -> las adjuntamos como mensajes multimedia. El resto (PDFs, etc.)
    se ignora porque el inbox todavía no sabe renderizar tipo 'document' para email."""
    attachments = []
    if not msg.is_multipart():
        return attachments

    for part in msg.walk():
        if part.is_multipart():
            continue
        content_type = part.get_content_type()
        disposition = str(part.get("Content-Disposition", ""))
        filename = part.get_filename()
        is_attachment = "attachment" in disposition.lower() or bool(filename)
        if not is_attachment or not content_type.startswith(("image/", "video/", "audio/")):
            continue

        data = part.get_payload(decode=True)
        if not data:
            continue
        attachments.append({"filename": filename or "adjunto", "content_type": content_type, "data": data})

    return attachments


def _parse_date(msg) -> int:
    date_header = msg.get("Date")
    try:
        return int(email.utils.parsedate_to_datetime(date_header).timestamp())
    except (TypeError, ValueError):
        return int(datetime.now(timezone.utc).timestamp())


def _strip_quoted_reply(body: str) -> str:
    """Corta el 'El X escribió:' / 'On X wrote:' y todo lo que citan los clientes de
    correo al responder, para quedarnos solo con el texto nuevo que escribió la persona."""
    if not body:
        return body

    match = _REPLY_HEADER_RE.search(body)
    if match:
        body = body[: match.start()]

    lines = body.splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith(">"):
            lines = lines[:i]
            break

    return "\n".join(lines).strip()


def _extract_body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition", "")):
                return _decode_payload(part)
        return ""
    return _decode_payload(msg)


def _decode_payload(part) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        return ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")
