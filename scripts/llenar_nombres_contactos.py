"""Llena el nombre de las conversaciones de Messenger e Instagram que no lo tienen.

Desde que existe app/services/profiles.py, las conversaciones nuevas toman el nombre
solas con el primer mensaje. Este script es para las que ya existían.

Uso (en la carpeta del proyecto, con el mismo .env del servidor):
    python -m scripts.llenar_nombres_contactos
"""
from app.database import SessionLocal
from app.models import Contact, Conversation, ConnectedAccount
from app.services import profiles


def main() -> None:
    db = SessionLocal()
    try:
        pending = (
            db.query(Conversation)
            .join(ConnectedAccount, ConnectedAccount.id == Conversation.connected_account_id)
            .filter(ConnectedAccount.platform.in_(("facebook", "instagram")),
                    (Conversation.contact_name.is_(None)) | (Conversation.contact_name == ""))
            .all()
        )
        print(f"Conversaciones sin nombre: {len(pending)}")
        filled = 0
        for conv in pending:
            name = profiles.fetch_name(conv.connected_account, conv.contact_id)
            if not name:
                print(f"  - {conv.connected_account.platform} {conv.contact_id}: Meta no devolvió el nombre")
                continue
            conv.contact_name = name
            if conv.crm_contact_id:
                contact = db.get(Contact, conv.crm_contact_id)
                if contact and not contact.name:
                    contact.name = name
            filled += 1
            print(f"  + {conv.connected_account.platform} {conv.contact_id}: {name}")
        db.commit()
        print(f"Listo: {filled} de {len(pending)} conversaciones ahora tienen nombre.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
