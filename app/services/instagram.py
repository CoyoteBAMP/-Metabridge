import httpx

API_BASE = "https://graph.instagram.com/v21.0"


def send_text(account, recipient_id: str, text: str, reply_to: str = None) -> dict:
    # Meta no documenta ni soporta reply_to en graph.instagram.com/{ig_id}/messages
    # (a diferencia de Messenger): siempre responde error_subcode 2534002 "mid
    # inválido" aunque sea el mid real de un mensaje recién recibido. Se ignora
    # para no romper el envío; el hilo se sigue mostrando bien en nuestro inbox.
    url = f"{API_BASE}/{account.platform_account_id}/messages"
    body = {"recipient": {"id": recipient_id}, "message": {"text": text}}
    r = httpx.post(
        url,
        json=body,
        headers={"Authorization": f"Bearer {account.access_token}"},
        timeout=15,
    )
    return r.json()


def reply_to_story(account, recipient_id: str, text: str) -> dict:
    return send_text(account, recipient_id, text)


def send_attachment(account, recipient_id: str, attachment_type: str, url: str, reply_to: str = None) -> dict:
    api_url = f"{API_BASE}/{account.platform_account_id}/messages"
    body = {
        "recipient": {"id": recipient_id},
        "message": {"attachment": {"type": attachment_type, "payload": {"url": url, "is_reusable": True}}},
    }
    r = httpx.post(
        api_url,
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
