import io
import json
import os
import requests

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
URL = f"https://api.telegram.org/bot{TOKEN}"


def _klavye(butonlar, sutun=1):
    """butonlar: [(yazı, callback_data)] -> Telegram satır içi klavye."""
    if not butonlar:
        return None
    satirlar = [butonlar[i:i + sutun] for i in range(0, len(butonlar), sutun)]
    return json.dumps({"inline_keyboard": [[{"text": y[:60], "callback_data": d[:64]} for y, d in s]
                                           for s in satirlar]}, ensure_ascii=False)


def mesaj(metin, chat_id=None, butonlar=None, sutun=1):
    veri = {"chat_id": chat_id or CHAT_ID, "text": metin, "parse_mode": "HTML",
            "disable_web_page_preview": True}
    k = _klavye(butonlar, sutun)
    if k:
        veri["reply_markup"] = k
    r = requests.post(f"{URL}/sendMessage", data=veri, timeout=30)
    r.raise_for_status()
    return r.json().get("result", {})


def gorsel(img, aciklama="", chat_id=None, butonlar=None, sutun=1):
    b = io.BytesIO()
    img.save(b, "PNG")
    b.seek(0)
    veri = {"chat_id": chat_id or CHAT_ID, "caption": aciklama, "parse_mode": "HTML"}
    k = _klavye(butonlar, sutun)
    if k:
        veri["reply_markup"] = k
    r = requests.post(f"{URL}/sendPhoto", data=veri,
                      files={"photo": ("secimler.png", b, "image/png")}, timeout=60)
    r.raise_for_status()
    return r.json().get("result", {})


def duzenle(chat_id, mesaj_id, metin, butonlar=None, sutun=1):
    veri = {"chat_id": chat_id, "message_id": mesaj_id, "text": metin, "parse_mode": "HTML",
            "disable_web_page_preview": True}
    k = _klavye(butonlar, sutun)
    if k:
        veri["reply_markup"] = k
    r = requests.post(f"{URL}/editMessageText", data=veri, timeout=30)
    return r.ok  # içerik aynıysa Telegram hata verir; sorun değil


def dugme_cevapla(callback_id, metin=""):
    requests.post(f"{URL}/answerCallbackQuery",
                  data={"callback_query_id": callback_id, "text": metin}, timeout=15)


def mac_dugmeleri(maclar):
    """Her maç için 'canlı durum' düğmesi. maclar: [{id, ev, dep}]"""
    out, gorulen = [], set()
    for m in maclar:
        if m["id"] in gorulen:
            continue
        gorulen.add(m["id"])
        ev, dep = m["ev"][:16], m["dep"][:16]
        out.append((f"📊 {ev} – {dep}", f"d:{m['id']}"))
    return out


def sohbet():
    r = requests.get(f"{URL}/getChat", params={"chat_id": CHAT_ID}, timeout=30)
    return r.json().get("result", {})


def sabitle(mesaj_id):
    requests.post(f"{URL}/pinChatMessage", data={"chat_id": CHAT_ID, "message_id": mesaj_id,
                                                  "disable_notification": True}, timeout=30)
