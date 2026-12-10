"""Herkese açık Telegram kanallarından tahmin okuma (/tg).

Telegram her açık kanalın son mesajlarını giriş gerektirmeyen https://t.me/s/<kanal> sayfasında gösterir;
bot buradan okur (hesap/oturum gerekmez). Özel kanallar ve gruplar bu yolla okunamaz.
Mesaj metni + fotoğraflar (kupon görselleri) Gemini'ye verilir (insta.py ile aynı istem ve JSON biçimi).

Kullanıcı isteğiyle kanallar kontrolsüz eklenir ve reklamlı mesajlar da okunur. Gemini istemi bahis sitesi adı,
bonus kodu ve link yazmamasını söyler; bot mesajlarına yalnızca maç/seçim/oran taşınır.
(kanal_kontrol() artık kullanılmıyor; istenirse tek kanal için elle çağrılabilir.)
"""
import base64
import html
import json
import os
import re
from datetime import datetime, timedelta, timezone

import requests

import insta
import video

KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")
TAKIP_YOLU = os.path.join(KAYIT, "tg_takip.json")
UA = {"User-Agent": "Mozilla/5.0 (compatible; AnalizliaBot/1.0)"}
REKLAM = re.compile(
    r"bonus|deneme|freespin|free spin|çevrimsiz|cevrimsiz|yatırım(sız)?|yatirim(siz)?|kayıt ol|kayit ol|üye ol|uye ol|"
    r"giriş adres|giris adres|güncel giriş|guncel giris|link|casino|slot|rulet|canlı destek|promosyon|"
    r"\bbet\w*\b|\w+bet\b|referans|reklam|vip grup|ücretli|ucretli|şike|sike|%100 kazanç|kesin kazanç",
    re.I)
REKLAM_ESIK = 0.35       # son mesajların %35'inden fazlası reklamsa kanal eklenmez


def takip_listesi():
    try:
        with open(TAKIP_YOLU, encoding="utf-8") as fh:
            return json.load(fh).get("kanallar", [])
    except (FileNotFoundError, ValueError):
        return []


def takip_yaz(kanallar):
    os.makedirs(KAYIT, exist_ok=True)
    with open(TAKIP_YOLU, "w", encoding="utf-8") as fh:
        json.dump({"kanallar": sorted(set(kanallar))}, fh, ensure_ascii=False, indent=1)


def kanal_adi(s):
    s = s.strip().lstrip("@")
    m = re.search(r"t(?:elegram)?\.me/(?:s/)?([A-Za-z0-9_]{4,32})", s)
    if m:
        s = m.group(1)
    return s.lower() if re.fullmatch(r"[A-Za-z0-9_]{4,32}", s) else None


def _temizle(h):
    h = re.sub(r"<br\s*/?>", "\n", h)
    return html.unescape(re.sub(r"<[^>]+>", "", h)).strip()


def mesajlar(kanal):
    """t.me/s/<kanal> -> (başlık, [{id, zaman, metin, fotolar}]) — son ~20 mesaj."""
    r = requests.get(f"https://t.me/s/{kanal}", headers=UA, timeout=25, allow_redirects=False)
    if r.status_code != 200:
        return None, []
    s = r.text
    baslik = re.search(r'<meta property="og:title" content="([^"]*)"', s)
    baslik = html.unescape(baslik.group(1)) if baslik else kanal
    out = []
    for blok in s.split('class="tgme_widget_message_wrap')[1:]:
        pid = re.search(r'data-post="([^"]+)"', blok)
        zm = re.search(r'<time datetime="([^"]+)"', blok)
        if not pid or not zm:
            continue
        metin = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', blok, re.S)
        fotolar = re.findall(r"tgme_widget_message_photo_wrap[^\"]*\"[^>]*style=\"[^\"]*background-image:url\('([^']+)'\)", blok)
        out.append({"id": pid.group(1), "zaman": datetime.fromisoformat(zm.group(1)),
                    "metin": _temizle(metin.group(1)) if metin else "", "fotolar": fotolar[:3]})
    return baslik, out


def reklam_mi(m):
    return bool(REKLAM.search(m.get("metin") or ""))


def kanal_kontrol(kanal):
    """(uygun_mu, açıklama, başlık)"""
    baslik, ms = mesajlar(kanal)
    if baslik is None:
        return False, "kanal bulunamadı ya da herkese açık değil", None
    if not ms:
        return False, "kanalın herkese açık mesajı yok", baslik
    oran = sum(reklam_mi(m) for m in ms) / len(ms)
    if oran > REKLAM_ESIK or REKLAM.search(baslik):
        return False, f"reklam/bahis sitesi kanalı gibi görünüyor (mesajların %{oran * 100:.0f}'i reklam)", baslik
    son = max(m["zaman"] for m in ms)
    if datetime.now(timezone.utc) - son > timedelta(days=30):
        return False, f"kanal aktif değil (son mesaj {son:%d.%m.%Y})", baslik
    return True, "", baslik


def yeni_mesajlar(kanal, saat=36):
    _, ms = mesajlar(kanal)
    sinir = datetime.now(timezone.utc) - timedelta(hours=saat)
    # kullanıcı isteği: reklam içeren mesajlar da okunur (Gemini yalnızca tahminleri çıkarır, link/site adı taşımaz)
    return [m for m in ms if m["zaman"] >= sinir and (m["metin"] or m["fotolar"])]


def mesaji_oku(m, maclar):
    parcalar = []
    for url in m["fotolar"]:
        try:
            veri = requests.get(url, headers=UA, timeout=30).content
            parcalar.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(veri).decode()}})
        except requests.RequestException:
            continue
    parcalar.append({"text": insta._istem(maclar, m["metin"]).replace("Instagram gönderisi", "Telegram kanal mesajı")})
    govde = {"contents": [{"parts": parcalar}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    metin, model, _ = video.gemini_istek(govde, 120)
    if metin is None:
        return {"hata": model}
    try:
        return json.loads(re.sub(r"^```(?:json)?|```$", "", metin.strip()).strip())
    except ValueError as e:
        return {"hata": f"yanıt okunamadı: {e}"}


def kaydet(gun, kayitlar):
    yol = os.path.join(KAYIT, f"tg_{gun}.json")
    try:
        with open(yol, encoding="utf-8") as fh:
            d = json.load(fh)
    except (FileNotFoundError, ValueError):
        d = {"mesajlar": []}
    gor = {x["mesaj_id"] for x in d["mesajlar"]}
    d["mesajlar"] += [k for k in kayitlar if k["mesaj_id"] not in gor]
    os.makedirs(KAYIT, exist_ok=True)
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1, default=str)


def okunmus(gun):
    try:
        with open(os.path.join(KAYIT, f"tg_{gun}.json"), encoding="utf-8") as fh:
            return {x["mesaj_id"]: x for x in json.load(fh).get("mesajlar", [])}
    except (FileNotFoundError, ValueError):
        return {}


def tahminler(maclar, mac_bul, sinir=20):
    """Takipteki kanalların bugünkü maçlara tahminleri: ({mac_id: [(kanal, tahmin, link)]}, hata, eşleşmeyen)"""
    gun = datetime.now(timezone(timedelta(hours=3))).date().isoformat()
    onceki, yeni, out, hata, okunan, eslesmeyen = okunmus(gun), [], {}, None, 0, []
    for kanal in takip_listesi():
        try:
            ms = yeni_mesajlar(kanal)
        except requests.RequestException as e:
            hata = f"@{kanal}: {e}"[:120]
            continue
        for m in ms:
            if m["id"] in onceki:
                r = onceki[m["id"]]["sonuc"]
            elif okunan < sinir:
                r = mesaji_oku(m, maclar)
                okunan += 1
                if r.get("hata"):
                    hata = r["hata"]
                    if "kota" in hata:
                        break
                    continue
                yeni.append({"mesaj_id": m["id"], "kanal": kanal, "zaman": m["zaman"].isoformat(), "sonuc": r})
            else:
                continue
            for t in r.get("tahminler") or []:
                if not isinstance(t, dict):
                    continue
                mac = mac_bul(t.get("mac"), maclar)
                if mac:
                    out.setdefault(mac["id"], []).append((kanal, t, f"https://t.me/{m['id']}"))
                else:
                    eslesmeyen.append((kanal, t))
    if yeni:
        kaydet(gun, yeni)
    return out, hata, eslesmeyen
