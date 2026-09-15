import httpx

API_URL = "https://graph.facebook.com/v19.0"


def send_message(account, to: str, payload: dict, reply_to: str = None) -> dict:
    data = {"messaging_product": "whatsapp", "to": to, **payload}
    if reply_to:
        data["context"] = {"message_id": reply_to}
    r = httpx.post(
        f"{API_URL}/{account.phone_number_id}/messages",
        json=data,
        headers={"Authorization": f"Bearer {account.access_token}"},
        timeout=15,
    )
    return r.json()


def send_text(account, to: str, text: str, reply_to: str = None) -> dict:
    return send_message(account, to, {"type": "text", "text": {"body": text}}, reply_to)


def send_template(account, to: str, template_name: str, lang: str = "es") -> dict:
    return send_message(account, to, {
        "type": "template",
        "template": {"name": template_name, "language": {"code": lang}},
    })


def send_image(account, to: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    payload = {"link": url}
    if caption:
        payload["caption"] = caption
    return send_message(account, to, {"type": "image", "image": payload}, reply_to)


def send_video(account, to: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    payload = {"link": url}
    if caption:
        payload["caption"] = caption
    return send_message(account, to, {"type": "video", "video": payload}, reply_to)


def send_audio(account, to: str, url: str, caption: str = None, reply_to: str = None) -> dict:
    return send_message(account, to, {"type": "audio", "audio": {"link": url}}, reply_to)


def get_media_url(account, media_id: str) -> str:
    r = httpx.get(
        f"{API_URL}/{media_id}",
        headers={"Authorization": f"Bearer {account.access_token}"},
        timeout=15,
    )
    return r.json().get("url")


def download_media(account, media_url: str) -> tuple[bytes, str]:
    r = httpx.get(
        media_url,
        headers={"Authorization": f"Bearer {account.access_token}"},
        timeout=15,
    )
    return r.content, r.headers.get("content-type", "application/octet-stream")
