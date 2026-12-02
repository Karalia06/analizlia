import io
import os
import requests

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
URL = f"https://api.telegram.org/bot{TOKEN}"


def mesaj(metin, chat_id=None):
    r = requests.post(f"{URL}/sendMessage", data={
        "chat_id": chat_id or CHAT_ID, "text": metin, "parse_mode": "HTML",
        "disable_web_page_preview": True}, timeout=30)
    r.raise_for_status()


def gorsel(img, aciklama="", chat_id=None):
    b = io.BytesIO()
    img.save(b, "PNG")
    b.seek(0)
    r = requests.post(f"{URL}/sendPhoto",
                      data={"chat_id": chat_id or CHAT_ID, "caption": aciklama,
                            "parse_mode": "HTML"},
                      files={"photo": ("secimler.png", b, "image/png")}, timeout=60)
    r.raise_for_status()
