"""Kullanıcının oynadığı kuponların canlı takibi.

Kullanıcı bota kupon ekran görüntüsü atar → Gemini kuponu okur (maçlar, seçimler, oranlar, kupon tipi) →
maçlar ESPN'de eşleştirilir → canlı takipte her dakika kontrol edilir; gol, kırmızı kart, seçimin
tutuyor/tutmuyor durumuna geçmesi, maç sonu ve kuponun tutması/yatması anında Telegram'a bildirilir.

Gizlilik: repo herkese açık olduğu için yatırım tutarı ve olası kazanç KAYDEDİLMEZ; yalnızca maçlar,
seçimler ve oranlar kayitlar/kuponlarim.json'a yazılır.

Futbol: ESPN soccer/all (tek istek, ESPN'in izlediği tüm ligler). Basketbol: NBA. Hokey: NHL.
Takip edilemeyen ayaklar (ESPN'de olmayan lig, handikap, korner, oyuncu bahisleri) kuponda "elle" kalır.
"""
import base64
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests

import sonuc
import video

KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")
YOL = os.path.join(KAYIT, "kuponlarim.json")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard"
SPOR_ESPN = {"futbol": "soccer/all", "basketbol": "basketball/nba", "hokey": "hockey/nhl"}


# ------------------------------------------------------------------ kayıt
def yukle():
    try:
        with open(YOL, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return {"sayac": 0, "kuponlar": []}


def yaz(d):
    os.makedirs(KAYIT, exist_ok=True)
    with open(YOL, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)


# ------------------------------------------------------------------ Gemini ile okuma
ISTEM = """Bu bir iddaa/spor bahis kuponu ekran görüntüsü. SADECE şu JSON'u döndür, Türkçe:
{
 "kupon_mu": true/false,
 "kupon_tipi": "tekli" | "kombine" | "sistem",
 "sistem": null veya "3/4" gibi (sistem kuponuysa),
 "toplam_oran": sayı veya null,
 "yatirim": sayı veya null,
 "olasi_kazanc": sayı veya null,
 "ayaklar": [{"ev": "ev sahibi takım", "dep": "deplasman takımı", "spor": "futbol|basketbol|hokey|tenis|diger",
             "tarih": "YYYY-MM-DD veya null", "saat": "SS:DD veya null", "oran": sayı veya null,
             "secim": "standart yazım", "ham": "kuponda yazdığı gibi"}]
}
"secim" alanını şu standart biçimlerden biriyle yaz (uymuyorsa kupondaki yazımı kullan):
 futbol: "MS 1", "MS X", "MS 2", "ÇŞ 1-X", "ÇŞ X-2", "ÇŞ 1-2", "2,5 Üst", "2,5 Alt" (çizgi neyse),
         "KG Var", "KG Yok", "İY 1", "İY X", "İY 2", "İY 0,5 Üst", "İY 1,5 Alt" (çizgi neyse)
 basketbol/hokey: "MS 1", "MS 2" (uzatmalar dahil kazanan), "Toplam 215,5 Üst" / "Toplam 215,5 Alt"
Kuponda olmayan bir şeyi uydurma; okuyamadığın alanı null bırak."""


def oku(resim, mime="image/jpeg"):
    govde = {"contents": [{"parts": [{"inlineData": {"mimeType": mime, "data": base64.b64encode(resim).decode()}},
                                     {"text": ISTEM}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    metin, model, _ = video.gemini_istek(govde, 120)
    if metin is None:
        return {"hata": model}
    try:
        return json.loads(re.sub(r"^```(?:json)?|```$", "", metin.strip()).strip())
    except ValueError as e:
        return {"hata": f"kupon okunamadı: {e}"}


# ------------------------------------------------------------------ ESPN
_espn = {}


def espn_olaylari(spor, gunler):
    """{olay_id: olay} — aynı dakika içinde tekrar istenirse önbellekten."""
    kod = SPOR_ESPN.get(spor)
    if not kod:
        return []
    out = []
    for g in gunler:
        anahtar = (kod, g)
        if anahtar not in _espn or time.time() - _espn[anahtar][0] > 50:
            try:
                r = requests.get(ESPN.format(kod), params={"dates": g, "limit": 900}, timeout=30)
                r.raise_for_status()
                _espn[anahtar] = (time.time(), r.json().get("events", []))
            except Exception:
                _espn.setdefault(anahtar, (0, []))
        out += _espn[anahtar][1]
    return out


def _takimlar(o):
    c = o["competitions"][0]["competitors"]
    ev = next(x for x in c if x["homeAway"] == "home")
    dep = next(x for x in c if x["homeAway"] == "away")
    return ev, dep


def eslestir(ayak, olaylar):
    """Ayağı ESPN olayıyla eşleştir: iki takım adı da benzemeli (ters sıra da denenir)."""
    en, puan = None, 0
    for o in olaylar:
        ev, dep = _takimlar(o)
        e, d = ev["team"]["displayName"], dep["team"]["displayName"]
        b = min(sonuc.benzerlik(ayak["ev"], e), sonuc.benzerlik(ayak["dep"], d))
        ters = min(sonuc.benzerlik(ayak["ev"], d), sonuc.benzerlik(ayak["dep"], e))
        p = max(b, ters - 0.05)
        if p >= 0.6 and p > puan:
            en, puan = o, p
    return en


def durum(o):
    """Olaydan anlık durum: {'asama': pre|in|post, 'ev','dep','dk','iy': (e,d) veya None, 'iy_bitti', 'kirmizi': [...], 'goller': [...]}"""
    ev, dep = _takimlar(o)
    st = o["status"]
    asama = st["type"]["state"]
    if st["type"]["name"] in ("STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_ABANDONED"):
        asama = "iptal"
    detay = o["competitions"][0].get("details", []) or []
    ev_id = ev["team"]["id"]
    goller, kirmizi, iy_e, iy_d = [], [], 0, 0
    for d in detay:
        tur = (d.get("type") or {}).get("text", "")
        dk = (d.get("clock") or {}).get("displayValue", "")
        taraf = "ev" if (d.get("team") or {}).get("id") == ev_id else "dep"
        if "Goal" in tur or tur in ("Penalty - Scored", "Own Goal"):
            goller.append((dk, taraf))
            try:
                ilk = int(re.match(r"(\d+)", dk).group(1)) <= 45
            except (AttributeError, ValueError):
                ilk = False
            if ilk:
                if taraf == "ev":
                    iy_e += 1
                else:
                    iy_d += 1
        elif "Red Card" in tur:
            kirmizi.append((dk, taraf))
    period = st.get("period") or 0
    return {"asama": asama, "ev": int(ev.get("score") or 0), "dep": int(dep.get("score") or 0),
            "dk": st.get("displayClock", ""), "period": period, "iy": (iy_e, iy_d),
            "iy_bitti": asama == "post" or period >= 2 or st["type"]["name"] == "STATUS_HALFTIME",
            "goller": goller, "kirmizi": kirmizi,
            "ev_ad": ev["team"]["displayName"], "dep_ad": dep["team"]["displayName"]}


# ------------------------------------------------------------------ seçim değerlendirme
def degerlendir(secim, s, ters=False):
    """'tuttu' / 'yatti' (kesin) · 'tutuyor' / 'tutmuyor' (canlı) · 'bekliyor' · 'iptal' · None (takip edilemez)"""
    if s["asama"] == "iptal":
        return "iptal"
    if s["asama"] == "pre":
        return "bekliyor"
    e, d = (s["dep"], s["ev"]) if ters else (s["ev"], s["dep"])
    bitti = s["asama"] == "post"
    m = secim.strip()

    def sonuc_(kosul):
        return ("tuttu" if kosul else "yatti") if bitti else ("tutuyor" if kosul else "tutmuyor")

    iy = re.match(r"İY\s+(.*)$", m)
    if iy:
        ie, idp = (s["iy"][1], s["iy"][0]) if ters else s["iy"]
        alt = iy.group(1)
        biti = s["iy_bitti"]
        r = re.match(r"([1X2])$", alt)
        if r:
            k = {"1": ie > idp, "X": ie == idp, "2": ie < idp}[r.group(1)]
            return ("tuttu" if k else "yatti") if biti else ("tutuyor" if k else "tutmuyor")
        r = re.match(r"(\d+),5\s+(Üst|Alt)$", alt)
        if r:
            c, top = int(r.group(1)) + 0.5, ie + idp
            if r.group(2) == "Üst":
                return "tuttu" if top > c else ("yatti" if biti else "tutmuyor")
            return "yatti" if top > c else ("tuttu" if biti else "tutuyor")
        return None
    r = re.match(r"MS\s+([1X2])$", m)
    if r:
        return sonuc_({"1": e > d, "X": e == d, "2": e < d}[r.group(1)])
    r = re.match(r"(?:ÇŞ|Çifte Şans)\s+([1X2])-([1X2])$", m)
    if r:
        izin = set(r.groups())
        k = ("1" if e > d else "X" if e == d else "2") in izin
        return sonuc_(k)
    r = re.match(r"(?:Toplam\s+)?(\d+),5\s+(Üst|Alt)$", m)
    if r:
        c, top = int(r.group(1)) + 0.5, e + d
        if r.group(2) == "Üst":
            return "tuttu" if top > c else ("yatti" if bitti else "tutmuyor")
        return "yatti" if top > c else ("tuttu" if bitti else "tutuyor")
    if m == "KG Var":
        return "tuttu" if e > 0 and d > 0 else ("yatti" if bitti else "tutmuyor")
    if m == "KG Yok":
        return "yatti" if e > 0 and d > 0 else ("tuttu" if bitti else "tutuyor")
    return None


def kupon_sonucu(k):
    """'tuttu' / 'yatti' / 'devam'. Sistem kuponunda (ör. 3/4) en az 3 ayak tutunca kazanır."""
    d = [a.get("son_durum") for a in k["ayaklar"] if a.get("son_durum") != "iptal"]
    n = len(d)
    gerek = n
    if k.get("sistem"):
        try:
            gerek = min(int(x) for x in re.findall(r"\d+", str(k["sistem"]).split("/")[0]))
        except ValueError:
            gerek = n
    tuttu = sum(1 for x in d if x == "tuttu")
    yatti = sum(1 for x in d if x == "yatti")
    if n - yatti < gerek:
        return "yatti"
    if tuttu >= gerek:
        return "tuttu"
    return "devam"


SIMGE = {"tuttu": "✅", "yatti": "❌", "tutuyor": "🟢", "tutmuyor": "🔴", "bekliyor": "⏳", "iptal": "➖", None: "❔"}
