from typing import Optional


def detect_platform(payload: dict) -> Optional[str]:
    if (payload.get("object")) == "instagram":
        return "instagram"
    try:
        if payload["entry"][0]["changes"][0]["value"]["messaging_product"]:
            return "whatsapp"
    except (KeyError, IndexError):
        pass
    try:
        if payload["entry"][0]["messaging"]:
            return "facebook"
    except (KeyError, IndexError):
        pass
    return None


def normalize(platform: str, payload: dict) -> Optional[dict]:
    if platform == "whatsapp":
        return _normalize_whatsapp(payload)
    if platform == "facebook":
        return _normalize_facebook(payload)
    if platform == "instagram":
        return _normalize_instagram(payload)
    if platform == "telegram":
        return _normalize_telegram(payload)
    return None


def _normalize_telegram(payload: dict) -> Optional[dict]:
    message = payload.get("message")
    if not message:
        return None

    msg_type, content = _extract_telegram_content(message)
    if msg_type is None:
        return None

    chat_id = str(message["chat"]["id"])
    sender = message.get("from") or {}
    contact_name = " ".join(filter(None, [sender.get("first_name"), sender.get("last_name")])) or sender.get("username")

    reply_to = message.get("reply_to_message")
    reply_to_platform_msg_id = f"tg_{chat_id}_{reply_to['message_id']}" if reply_to else None

    return {
        "kind": "message",
        "direction": "inbound",
        "platform": "telegram",
        "from": chat_id,
        "platform_msg_id": f"tg_{chat_id}_{message['message_id']}",
        "type": msg_type,
        "content": content,
        "timestamp": str(message["date"]),
        "contact_name": contact_name,
        "reply_to_platform_msg_id": reply_to_platform_msg_id,
    }


def _extract_telegram_content(message: dict) -> tuple:
    if "text" in message:
        return "text", {"text": message.get("text")}
    if "photo" in message and message["photo"]:
        largest = message["photo"][-1]
        return "image", {"file_id": largest.get("file_id"), "caption": message.get("caption")}
    if "video" in message:
        video = message["video"]
        return "video", {"file_id": video.get("file_id"), "mime_type": video.get("mime_type"), "caption": message.get("caption")}
    if "voice" in message:
        voice = message["voice"]
        return "audio", {"file_id": voice.get("file_id"), "mime_type": voice.get("mime_type"), "caption": message.get("caption")}
    if "audio" in message:
        audio = message["audio"]
        return "audio", {"file_id": audio.get("file_id"), "mime_type": audio.get("mime_type"), "caption": message.get("caption")}
    if "document" in message:
        document = message["document"]
        return "document", {
            "file_id": document.get("file_id"),
            "mime_type": document.get("mime_type"),
            "filename": document.get("file_name"),
            "caption": message.get("caption"),
        }
    return None, None


def _normalize_whatsapp(payload: dict) -> Optional[dict]:
    try:
        value = payload["entry"][0]["changes"][0]["value"]
    except (KeyError, IndexError):
        return None

    account_id = value.get("metadata", {}).get("phone_number_id")

    if value.get("messages"):
        message = value["messages"][0]
        return {
            "kind": "message",
            "direction": "inbound",
            "platform": "whatsapp",
            "from": message["from"],
            "platform_msg_id": message["id"],
            "type": message.get("type", "other"),
            "content": _extract_whatsapp_content(message),
            "timestamp": message["timestamp"],
            "contact_name": value.get("contacts", [{}])[0].get("profile", {}).get("name"),
            "account_id": account_id,
            "reply_to_platform_msg_id": message.get("context", {}).get("id"),
        }

    if value.get("statuses"):
        status = value["statuses"][0]
        return {
            "kind": "status",
            "platform": "whatsapp",
            "platform_msg_id": status["id"],
            "status": status["status"],
            "timestamp": status.get("timestamp"),
            "account_id": account_id,
        }

    if value.get("message_echoes"):
        echo = value["message_echoes"][0]
        echo_type = echo.get("type", "other")
        return {
            "kind": "message",
            "direction": "outbound",
            "platform": "whatsapp",
            "from": echo["to"],
            "platform_msg_id": echo["id"],
            "type": echo_type if echo_type in ("text", "image", "audio", "video", "document") else "other",
            "content": _extract_whatsapp_echo_content(echo),
            "timestamp": echo.get("timestamp"),
            "contact_name": None,
            "reply_to_platform_msg_id": echo.get("context", {}).get("id"),
            "account_id": account_id,
        }

    return None


def _normalize_facebook(payload: dict) -> Optional[dict]:
    try:
        messaging = payload["entry"][0]["messaging"][0]
    except (KeyError, IndexError):
        return None

    if not messaging.get("message"):
        return None

    is_echo = messaging["message"].get("is_echo", False)
    contact_id = messaging["recipient"]["id"] if is_echo else messaging["sender"]["id"]
    msg_type, content = _extract_attachment_content(messaging["message"])

    return {
        "kind": "message",
        "direction": "outbound" if is_echo else "inbound",
        "platform": "facebook",
        "from": contact_id,
        "platform_msg_id": messaging["message"]["mid"],
        "type": msg_type,
        "content": content,
        "timestamp": str(int(messaging["timestamp"]) // 1000),
        "contact_name": None,
        "account_id": payload["entry"][0]["id"],
        "reply_to_platform_msg_id": messaging["message"].get("reply_to", {}).get("mid"),
    }


def _extract_attachment_content(message: dict) -> tuple:
    attachments = message.get("attachments")
    if not attachments:
        return "text", {"text": message.get("text")}

    attachment = attachments[0]
    att_type = attachment.get("type", "file")
    msg_type = att_type if att_type in ("image", "video", "audio") else "document"
    return msg_type, {"url": attachment.get("payload", {}).get("url")}


def _normalize_instagram(payload: dict) -> Optional[dict]:
    try:
        entry = payload["entry"][0]
    except (KeyError, IndexError):
        return None

    # Formato "messaging" (Messenger-style, producción histórica de Instagram DMs)
    if entry.get("messaging"):
        messaging = entry["messaging"][0]
        if not messaging.get("message"):
            return None

        is_echo = messaging["message"].get("is_echo", False)
        contact_id = messaging["recipient"]["id"] if is_echo else messaging["sender"]["id"]
        msg_type, content = _extract_attachment_content(messaging["message"])

        return {
            "kind": "message",
            "direction": "outbound" if is_echo else "inbound",
            "platform": "instagram",
            "from": contact_id,
            "platform_msg_id": messaging["message"]["mid"],
            "type": msg_type,
            "content": content,
            "timestamp": str(int(messaging["timestamp"]) // 1000),
            "contact_name": None,
            "account_id": entry["id"],
            "reply_to_platform_msg_id": messaging["message"].get("reply_to", {}).get("mid"),
        }

    # Formato "changes" (el que usa el botón "Enviar a mi servidor" del dashboard de Meta)
    try:
        value = entry["changes"][0]["value"]
    except (KeyError, IndexError):
        return None

    message = value.get("message")
    if not message:
        return None

    is_echo = message.get("is_echo", False)
    contact_id = value["recipient"]["id"] if is_echo else value["sender"]["id"]
    msg_type, content = _extract_attachment_content(message)

    return {
        "kind": "message",
        "direction": "outbound" if is_echo else "inbound",
        "platform": "instagram",
        "from": contact_id,
        "platform_msg_id": message["mid"],
        "type": msg_type,
        "content": content,
        "timestamp": str(value["timestamp"]),
        "contact_name": None,
        "account_id": entry["id"],
        "reply_to_platform_msg_id": message.get("reply_to", {}).get("mid"),
    }


def _extract_whatsapp_content(message: dict) -> dict:
    t = message.get("type", "other")
    if t == "text":
        return {"text": message.get("text", {}).get("body")}
    if t == "image":
        media = message.get("image", {})
        return {"media_id": media.get("id"), "mime_type": media.get("mime_type"), "caption": media.get("caption")}
    if t == "audio":
        media = message.get("audio", {})
        return {"media_id": media.get("id"), "mime_type": media.get("mime_type")}
    if t == "video":
        media = message.get("video", {})
        return {"media_id": media.get("id"), "mime_type": media.get("mime_type"), "caption": media.get("caption")}
    if t == "document":
        media = message.get("document", {})
        return {"media_id": media.get("id"), "mime_type": media.get("mime_type"), "filename": media.get("filename")}
    return message.get(t, {})


def _extract_whatsapp_echo_content(echo: dict) -> dict:
    t = echo.get("type", "other")
    if t == "text":
        return {"text": echo.get("text", {}).get("body")}
    if t in ("image", "audio", "video", "document"):
        return _extract_whatsapp_content(echo)
    if t == "revoke":
        return {"event": "revoke", "original_message_id": echo.get("revoke", {}).get("original_message_id")}
    if t == "edit":
        edit = echo.get("edit", {})
        return {
            "event": "edit",
            "original_message_id": edit.get("original_message_id"),
            "message": edit.get("message"),
        }
    return echo.get(t, {})
