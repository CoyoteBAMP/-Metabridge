import httpx

API_URL = "https://graph.facebook.com/v19.0/me/messages"


def send_text(account, recipient_id: str, text: str, reply_to: str = None) -> dict:
    body = {"recipient": {"id": recipient_id}, "message": {"text": text}}
    if reply_to:
        body["reply_to"] = {"mid": reply_to}
    r = httpx.post(
        API_URL,
        json=body,
        headers={"Authorization": f"Bearer {account.access_token}"},
        timeout=15,
    )
    return r.json()


def send_attachment(account, recipient_id: str, attachment_type: str, url: str, reply_to: str = None) -> dict:
    body = {
        "recipient": {"id": recipient_id},
        "message": {"attachment": {"type": attachment_type, "payload": {"url": url, "is_reusable": True}}},
    }
    if reply_to:
        body["reply_to"] = {"mid": reply_to}
    r = httpx.post(
        API_URL,
        json=body,
        headers={"Authorization": f"Bearer {account.access_token}"},
        timeout=15,
    )
    return r.json()


def send_image(account, recipient_id: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    return send_attachment(account, recipient_id, "image", url, reply_to)


def send_video(account, recipient_id: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    return send_attachment(account, recipient_id, "video", url, reply_to)


def send_audio(account, recipient_id: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    return send_attachment(account, recipient_id, "audio", url, reply_to)


def send_quick_replies(account, recipient_id: str, text: str, options: list) -> dict:
    quick_replies = [
        {"content_type": "text", "title": o["title"], "payload": o["payload"]}
        for o in options
    ]
    r = httpx.post(
        API_URL,
        json={
            "recipient": {"id": recipient_id},
            "message": {"text": text, "quick_replies": quick_replies},
        },
        headers={"Authorization": f"Bearer {account.access_token}"},
        timeout=15,
    )
    return r.json()
