"""Instagram tahmin sayfalarını takip (/insta).

Resmi Instagram Graph API "Business Discovery": kendi Instagram işletme/içerik üreticisi hesabın
üzerinden, başka herkese açık işletme/içerik üreticisi hesaplarının gönderileri (açıklama, görsel/video
linki, tarih) okunur. Kazıma yok. Kişisel (profesyonel olmayan) hesaplar bu yolla okunamaz.
  META_IG_TOKEN  : Graph API Explorer'dan alınan, uzatılmış (60 gün) kullanıcı erişim anahtarı
                   (izinler: instagram_basic, pages_show_list, pages_read_engagement, business_management)
  META_IG_USER_ID: isteğe bağlı; yoksa anahtarla bağlı Facebook sayfasından otomatik bulunur.
Gönderi açıklaması + görseller (kupon ekran görüntüleri) + kısa videolar Gemini'ye verilir;
bugünün maç listesine göre tahminler JSON olarak çıkarılır, botun ihtimalleriyle karşılaştırılır.
Takip listesi: kayitlar/insta_takip.json · sonuçlar: kayitlar/insta_GÜN.json (sayfa karnesi için).
"""
import base64
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import requests

import video

TOKEN = os.environ.get("META_IG_TOKEN", "")
IG_ID = os.environ.get("META_IG_USER_ID", "")
GRAPH = "https://graph.facebook.com"
KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")
TAKIP_YOLU = os.path.join(KAYIT, "insta_takip.json")
EN_BUYUK_MB = 18          # bundan büyük videolar Gemini'ye satır içi verilemez; sadece kapak görseli kullanılır


class InstaHata(Exception):
    pass


# ------------------------------------------------------------------ takip listesi
def takip_listesi():
    try:
        with open(TAKIP_YOLU, encoding="utf-8") as fh:
            return json.load(fh).get("sayfalar", [])
    except (FileNotFoundError, ValueError):
        return []


def takip_yaz(sayfalar):
    os.makedirs(KAYIT, exist_ok=True)
    with open(TAKIP_YOLU, "w", encoding="utf-8") as fh:
        json.dump({"sayfalar": sorted(set(sayfalar))}, fh, ensure_ascii=False, indent=1)


def kullanici_adi(s):
    s = s.strip().lstrip("@")
    m = re.search(r"instagram\.com/([A-Za-z0-9._]+)", s)
    if m:
        s = m.group(1)
    return s.lower() if re.fullmatch(r"[A-Za-z0-9._]{1,30}", s) else None


# ------------------------------------------------------------------ Graph API
def _get(yol, **p):
    if not TOKEN:
        raise InstaHata("META_IG_TOKEN yok")
    p["access_token"] = TOKEN
    r = requests.get(f"{GRAPH}/{yol}", params=p, timeout=30)
    try:
        d = r.json()
    except ValueError:
        raise InstaHata(f"Graph API yanıtı okunamadı ({r.status_code})")
    if "error" in d:
        e = d["error"]
        if e.get("code") == 190:
            raise InstaHata("Instagram anahtarının süresi dolmuş ya da geçersiz; yenisini alıp "
                            "META_IG_TOKEN'ı güncelle")
        if e.get("code") in (4, 17, 32, 613):
            raise InstaHata("Instagram saatlik istek sınırı doldu, biraz sonra tekrar dene")
        raise InstaHata(e.get("error_user_msg") or e.get("message", "bilinmeyen hata"))
    return d


_ig_id = {"v": IG_ID}


def benim_ig_id():
    if _ig_id["v"]:
        return _ig_id["v"]
    d = _get("me/accounts", fields="name,instagram_business_account{id,username}", limit=50)
    for s in d.get("data", []):
        iba = s.get("instagram_business_account")
        if iba:
            _ig_id["v"] = iba["id"]
            return iba["id"]
    raise InstaHata("Anahtara bağlı bir Facebook sayfasında Instagram işletme hesabı bulunamadı. "
                    "Instagram hesabın 'Profesyonel' olmalı ve Facebook sayfana bağlanmalı.")


def sayfa_gonderileri(kadi, saat=36, adet=12):
    """Bir sayfanın son `saat` içindeki gönderileri."""
    alanlar = (f"business_discovery.username({kadi}){{username,name,followers_count,"
               f"media.limit({adet}){{id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,"
               f"children{{media_type,media_url,thumbnail_url}}}}}}")
    try:
        d = _get(benim_ig_id(), fields=alanlar)
    except InstaHata as e:
        if "business_discovery" in str(e).lower() or "invalid user id" in str(e).lower() or "cannot be found" in str(e).lower():
            raise InstaHata(f"@{kadi} okunamadı: hesap yok, gizli ya da işletme/içerik üreticisi hesabı değil")
        raise
    bd = d.get("business_discovery", {})
    sinir = datetime.now(timezone.utc) - timedelta(hours=saat)
    out = []
    for g in bd.get("media", {}).get("data", []):
        t = datetime.fromisoformat(g["timestamp"].replace("+0000", "+00:00"))
        if t >= sinir:
            g["zaman"] = t
            g["sayfa"] = bd.get("username", kadi)
            g["takipci"] = bd.get("followers_count")
            out.append(g)
    return out


def sayfa_var_mi(kadi):
    try:
        alanlar = f"business_discovery.username({kadi}){{username,name,followers_count,media_count}}"
        bd = _get(benim_ig_id(), fields=alanlar).get("business_discovery", {})
        return bd or None
    except InstaHata:
        raise


# ------------------------------------------------------------------ Gemini ile okuma
def _medya_parcalari(g):
    """Gönderinin görselleri/kısa videosu -> Gemini inline_data parçaları (en fazla 4)."""
    ogeler = []
    if g.get("media_type") == "CAROUSEL_ALBUM":
        ogeler = (g.get("children") or {}).get("data", [])[:4]
    else:
        ogeler = [g]
    parcalar = []
    for o in ogeler:
        url, mime = None, None
        if o.get("media_type") == "VIDEO":
            url, mime = o.get("media_url"), "video/mp4"
        else:
            url, mime = o.get("media_url"), "image/jpeg"
        if not url:
            continue
        try:
            r = requests.get(url, timeout=40, stream=True)
            r.raise_for_status()
            veri = r.raw.read(EN_BUYUK_MB * 1024 * 1024 + 1, decode_content=True)
            if len(veri) > EN_BUYUK_MB * 1024 * 1024:
                if o.get("thumbnail_url"):   # büyük video: kapak görseli
                    veri = requests.get(o["thumbnail_url"], timeout=30).content
                    mime = "image/jpeg"
                else:
                    continue
        except requests.RequestException:
            continue
        parcalar.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(veri).decode()}})
    return parcalar


def _istem(maclar, aciklama):
    liste = "\n".join(f"- {m['ev']} – {m['dep']} ({m.get('spor', 'futbol')})" for m in maclar)
    return f"""Aşağıdaki Instagram gönderisi bir tahmin/analiz sayfasına ait. Görselleri (kupon ekran görüntüsü,
tablo, yazı), videoyu ve açıklamayı incele. Bugünün maç listesi:
{liste}

SADECE şu JSON'u döndür, başka metin yazma, Türkçe yaz:
{{
 "tahmin_iceriyor": true/false,
 "tahminler": [{{"mac": "listedeki yazımıyla 'Ev – Dep'", "pazar": "ms|cifte_sans|ust_alt|kg|skor|kazanan|toplam|handikap|diger",
                 "secim": "örn 1, X, 2, 1X, ust, alt, var, yok, 2-1, takım adı", "cizgi": null veya sayı,
                 "oran": null veya gönderide yazan oran, "gerekce": "gönderideki kısa gerekçe"}}],
 "kupon": {{"var_mi": true/false, "toplam_oran": null veya sayı}},
 "yorum_ozeti": "gönderideki analiz/yorumun 1-2 cümlelik özeti"
}}
Yalnızca gönderide açıkça yazan/söylenen tahminleri al, uydurma. Listede olmayan maçları "mac" alanında
gönderideki yazımıyla ver. Bahis sitesi adı, bonus kodu, link yazma.

Gönderi açıklaması:
\"\"\"{(aciklama or '')[:3000]}\"\"\""""


def gonderiyi_oku(g, maclar):
    if not video.GEMINI_ANAHTAR:
        return {"hata": "GEMINI_API_KEY yok"}
    parcalar = _medya_parcalari(g) + [{"text": _istem(maclar, g.get("caption"))}]
    govde = {"contents": [{"parts": parcalar}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    son = ""
    for model in video.MODELLER:
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": video.GEMINI_ANAHTAR}, json=govde, timeout=180)
        except requests.RequestException as e:
            son = str(e)[:120]
            continue
        if r.status_code == 404:
            continue
        if r.status_code == 429:
            return {"hata": "Gemini günlük ücretsiz kotası doldu"}
        if r.status_code >= 400:
            son = r.text[:160]
            continue
        try:
            metin = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(re.sub(r"^```(?:json)?|```$", "", metin.strip()).strip())
        except (KeyError, IndexError, ValueError) as e:
            son = f"yanıt okunamadı: {e}"
    return {"hata": son or "Gemini yanıt vermedi"}


def kaydet(gun, kayitlar):
    yol = os.path.join(KAYIT, f"insta_{gun}.json")
    try:
        with open(yol, encoding="utf-8") as fh:
            d = json.load(fh)
    except (FileNotFoundError, ValueError):
        d = {"gonderiler": []}
    gor = {x["gonderi_id"] for x in d["gonderiler"]}
    d["gonderiler"] += [k for k in kayitlar if k["gonderi_id"] not in gor]
    os.makedirs(KAYIT, exist_ok=True)
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1, default=str)


def okunmus_gonderiler(gun):
    try:
        with open(os.path.join(KAYIT, f"insta_{gun}.json"), encoding="utf-8") as fh:
            return {x["gonderi_id"]: x for x in json.load(fh).get("gonderiler", [])}
    except (FileNotFoundError, ValueError):
        return {}
