"""YouTube yorumlarından taraftar tahminleri (/yorumlar).

Resmi API'lerle, herkese açık içerik okunur:
  • YouTube Data API v3 (YOUTUBE_API_KEY): maç önü / tahmin videoları ve yorumları.
    Kota: günlük 10.000 birim; video araması 100, yorum sayfası 1 birim. Maç başına ≈ 105 birim.
Instagram/Facebook kullanılmıyor: Meta API'si başka hesapların gönderi yorumlarına erişim vermiyor,
kazıma kullanım koşullarına aykırı.

Yorumlardan çıkarılanlar: skor tahminleri (2-1), "X kazanır", "ms 1/x/2", "2.5 üst/alt",
"kg var/yok", İngilizce "over 2.5", "btts", "X to win". Taraftar görüşü yanlıdır (kendi takımına
oy verir); /ortalama'ya katılmaz, yanında karşılaştırma olarak gösterilir.
"""
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import requests

import sohbet
import sonuc

YT_ANAHTAR = os.environ.get("YOUTUBE_API_KEY", "")
YT_VIDEO, YT_SAYFA = 3, 2           # maç başına en fazla 3 video × 2 sayfa (200) yorum
SUBLAR_GENEL = ["superlig", "soccer"]
TAKIM_SUB = {"galatasaray": "galatasaray", "fenerbahce": "fenerbahce", "besiktas": "besiktas",
             "trabzonspor": "trabzonspor", "arsenal": "Gunners", "liverpool": "LiverpoolFC",
             "manchester united": "reddevils", "manchester city": "MCFC", "chelsea": "chelseafc",
             "tottenham": "coys", "barcelona": "Barca", "real madrid": "realmadrid",
             "bayern": "fcbayern", "juventus": "Juve", "inter": "FCInterMilan", "ac milan": "ACMilan"}


def anahtarlar_var():
    return {"youtube": bool(YT_ANAHTAR)}


# ------------------------------------------------------------------ YouTube
def _yt(yol, **p):
    p["key"] = YT_ANAHTAR
    r = requests.get(f"https://www.googleapis.com/youtube/v3/{yol}", params=p, timeout=20)
    if r.status_code == 403:
        raise RuntimeError("YouTube kotası doldu ya da anahtar geçersiz")
    r.raise_for_status()
    return r.json()


def youtube_yorumlari(ev, dep, baslama, spor="futbol"):
    """Maçla ilgili son 4 günde yüklenmiş videolardan (video başlığı, yorumlar) listesi.
    Türkçe aramada 2'den az video çıkarsa İngilizce "prediction" araması da yapılır (+100 kota)."""
    if not YT_ANAHTAR:
        return [], []
    once = (baslama - timedelta(days=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ogeler = _yt("search", part="snippet", type="video", maxResults=8, order="relevance",
                 q=f"{ev} {dep} tahmin" + {"basketbol": " basketbol", "hokey": " buz hokeyi",
                                          "tenis": " tenis"}.get(spor, ""),
                 publishedAfter=once, relevanceLanguage="tr").get("items", [])
    if len([v for v in ogeler if _gecer(ev, v["snippet"]["title"]) or _gecer(dep, v["snippet"]["title"])]) < 2:
        ogeler += _yt("search", part="snippet", type="video", maxResults=8, order="relevance",
                      q=f"{ev} vs {dep} prediction", publishedAfter=once).get("items", [])
    videolar = []
    for v in ogeler:
        baslik = v["snippet"]["title"]
        # başlıkta iki takımdan en az biri geçmeli (alakasız videoları ele)
        if max(sonuc.benzerlik(ev, baslik), sonuc.benzerlik(dep, baslik)) < 0.6 and not (
                _gecer(ev, baslik) or _gecer(dep, baslik)):
            continue
        if (v["id"]["videoId"], baslik) not in videolar:
            videolar.append((v["id"]["videoId"], baslik))
        if len(videolar) >= YT_VIDEO:
            break
    videolar = list(dict.fromkeys(videolar))[:YT_VIDEO]
    yorumlar = []
    for vid, baslik in videolar:
        sayfa = None
        for _ in range(YT_SAYFA):
            try:
                c = _yt("commentThreads", part="snippet", videoId=vid, maxResults=100,
                        order="relevance", textFormat="plainText", **({"pageToken": sayfa} if sayfa else {}))
            except requests.HTTPError:
                break          # yorumları kapalı video
            for it in c.get("items", []):
                s = it["snippet"]["topLevelComment"]["snippet"]
                yorumlar.append({"kim": "yt:" + (s.get("authorChannelId", {}) or {}).get("value", s.get("authorDisplayName", "")),
                                 "metin": s.get("textDisplay", ""), "kaynak": "YouTube",
                                 "begeni": s.get("likeCount", 0)})
            sayfa = c.get("nextPageToken")
            if not sayfa:
                break
    return yorumlar, [b for _, b in videolar]


def _gecer(takim, metin):
    w = sohbet.kelimeler(metin)
    return any(sohbet._gecer_mi(k, w) for k in sohbet.takim_anahtarlari(takim))


# ------------------------------------------------------------------ tahmin çıkarma
_SKOR = re.compile(r"(?<![\d.,:/])(\d)\s?[-–:]\s?(\d)(?![\d.,:/%])")
_EN_UST = re.compile(r"\bover\s?2[.,]?5\b|\bo2[.,]5\b")
_EN_ALT = re.compile(r"\bunder\s?2[.,]?5\b|\bu2[.,]5\b")
_EN_KG = re.compile(r"\bbtts\b|both teams (to )?score")


def oylar(yorumlar, ev, dep):
    """Yorumlardan oy topla. Her kişi her pazarda 1 oy."""
    sonuc_oy, ust_oy, kg_oy, skorlar = {}, {}, {}, {}
    ornek = []
    for y in yorumlar:
        if sohbet.spam_mi(y["metin"]):
            continue
        n = sohbet.norm(y["metin"])
        ham = y["metin"].lower()
        kim = y["kim"]
        m = _SKOR.search(ham)
        if m and not re.search(r"\b(dk|dakika|min|minute)\b", n):
            a, b = int(m.group(1)), int(m.group(2))
            # "2-1 fener" gibi yazımlarda skor genelde kazanan takım tarafından; ad varsa ona göre çevir
            ev_var, dep_var = _gecer(ev, y["metin"]), _gecer(dep, y["metin"])
            if dep_var and not ev_var and a > b:
                a, b = b, a
            if a <= 7 and b <= 7:
                skorlar.setdefault(kim, (a, b))
                sonuc_oy.setdefault(kim, 0 if a > b else 1 if a == b else 2)
                ust_oy.setdefault(kim, a + b > 2.5)
                kg_oy.setdefault(kim, a > 0 and b > 0)
                if len(ornek) < 4:
                    ornek.append(y["metin"][:70])
                continue
        tercih = sohbet.tercihler([{"metin": y["metin"], "kim": kim, "t": 0}], ev, dep)
        for k in tercih:
            if k[0] == "kazanir":
                sonuc_oy.setdefault(kim, 0 if k[1] == "ev" else 2)
            elif k[0] == "beraberlik":
                sonuc_oy.setdefault(kim, 1)
            elif k[0] == "cizgi" and k[1] == 2.5:
                ust_oy.setdefault(kim, k[2] == "ust")
            elif k[0] == "kg":
                kg_oy.setdefault(kim, k[1] == "var")
        if _EN_UST.search(ham):
            ust_oy.setdefault(kim, True)
        elif _EN_ALT.search(ham):
            ust_oy.setdefault(kim, False)
        if _EN_KG.search(ham):
            kg_oy.setdefault(kim, not re.search(r"\bno btts\b|btts no", ham))
        if re.search(rf"\b{re.escape(sohbet.norm(ev).split()[0])}\b.*\b(to win|win|wins)\b", n):
            sonuc_oy.setdefault(kim, 0)
        elif re.search(rf"\b{re.escape(sohbet.norm(dep).split()[0])}\b.*\b(to win|win|wins)\b", n):
            sonuc_oy.setdefault(kim, 2)
    return sonuc_oy, ust_oy, kg_oy, skorlar, ornek


def taraftar_gorusu(ev, dep, baslama):
    """{'p': [..] veya None, 'ust', 'kg', 'n_sonuc', 'n_ust', 'n_kg', 'en_cok_skor', 'kaynaklar', 'yorum_sayisi'}"""
    yorumlar, kaynaklar, hatalar = [], [], []
    for f in (youtube_yorumlari,):
        try:
            y, k = f(ev, dep, baslama)
            yorumlar += y
            kaynaklar += k
        except Exception as e:
            hatalar.append(str(e)[:80])
            print("sosyal hata:", f.__name__, e, file=sys.stderr)
    s_oy, u_oy, k_oy, skorlar, ornek = oylar(yorumlar, ev, dep)

    def oran(sayilar, k):   # Laplace düzeltmesi: az oyla uç yüzde çıkmasın
        return [(sayilar.count(i) + 1) / (len(sayilar) + k) for i in range(k)]
    p = oran(list(s_oy.values()), 3) if len(s_oy) >= 5 else None
    ust = ((sum(u_oy.values()) + 1) / (len(u_oy) + 2)) if len(u_oy) >= 5 else None
    kg = ((sum(k_oy.values()) + 1) / (len(k_oy) + 2)) if len(k_oy) >= 5 else None
    sayim = {}
    for sk in skorlar.values():
        sayim[sk] = sayim.get(sk, 0) + 1
    en_cok = sorted(sayim.items(), key=lambda x: -x[1])[:3]
    return {"p": p, "ust": ust, "kg": kg, "n_sonuc": len(s_oy), "n_ust": len(u_oy), "n_kg": len(k_oy),
            "en_cok_skor": en_cok, "kaynaklar": kaynaklar, "yorum_sayisi": len(yorumlar),
            "ornek": ornek, "hatalar": hatalar,
            "platform": sorted({y["kaynak"] for y in yorumlar})}


# ------------------------------------------------------------------ basketbol
_SKOR_B = re.compile(r"(?<!\d)(\d{2,3})\s?[-–:]\s?(\d{2,3})(?!\d)")
_TOPLAM_B = re.compile(r"(\d{3})[.,]5\s*(ust|alt|over|under|u|a|o)\b|\b(over|under|o|u)\s?(\d{3})[.,]5")


def _son_ad(t):
    """NBA takımlarında yorumlarda genelde son kelime kullanılır (Celtics, Spurs)."""
    w = sohbet.norm(t).split()
    return w[-1] if w else ""


def _bahsediyor(takim, metin):
    return _gecer(takim, metin) or (len(_son_ad(takim)) >= 4 and _son_ad(takim) in sohbet.kelimeler(metin))


def oylar_basket(yorumlar, ev, dep, cizgi):
    kazanan, ust, skorlar, ornek = {}, {}, {}, []
    for y in yorumlar:
        if sohbet.spam_mi(y["metin"]):
            continue
        n, kim = sohbet.norm(y["metin"]), y["kim"]
        ev_v, dep_v = _bahsediyor(ev, y["metin"]), _bahsediyor(dep, y["metin"])
        m = _SKOR_B.search(y["metin"])
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 60 <= a <= 170 and 60 <= b <= 170 and a != b:
                if ev_v != dep_v:          # tek takım adı geçiyorsa kazanan o takımdır
                    yuksek, dusuk = max(a, b), min(a, b)
                    a, b = (yuksek, dusuk) if ev_v else (dusuk, yuksek)
                skorlar.setdefault(kim, (a, b))
                kazanan.setdefault(kim, a > b)
                if cizgi:
                    ust.setdefault(kim, a + b > cizgi)
                if len(ornek) < 4:
                    ornek.append(y["metin"][:70])
                continue
        if re.search(r"\b(kazanir|kazanacak|alir|alacak|yener|win|wins|to win)\b", n) and ev_v != dep_v:
            kazanan.setdefault(kim, ev_v)
        n2 = re.sub(r"(\d{3}) 5\b", r"\1.5", n)      # norm noktayı siler: "220 5" -> "220.5"
        for t in _TOPLAM_B.finditer(n2):
            L = int(t.group(1) or t.group(4)) + 0.5
            yon = (t.group(2) or t.group(3) or "")
            if cizgi and abs(L - cizgi) <= 3:
                ust.setdefault(kim, yon in ("ust", "over", "o"))
                break
    return kazanan, ust, skorlar, ornek


def taraftar_basket(ev, dep, baslama, cizgi):
    try:
        yorumlar, kaynaklar = youtube_yorumlari(ev, dep, baslama, spor="basketbol")
        hata = []
    except Exception as e:
        yorumlar, kaynaklar, hata = [], [], [str(e)[:80]]
    kaz, ust, skorlar, ornek = oylar_basket(yorumlar, ev, dep, cizgi)
    p_ev = (sum(kaz.values()) + 1) / (len(kaz) + 2) if len(kaz) >= 5 else None
    p_ust = (sum(ust.values()) + 1) / (len(ust) + 2) if len(ust) >= 5 else None
    ort = None
    if skorlar:
        ort = (sum(a for a, _ in skorlar.values()) / len(skorlar), sum(b for _, b in skorlar.values()) / len(skorlar))
    return {"ev": p_ev, "ust": p_ust, "n_kazanan": len(kaz), "n_ust": len(ust), "ort_skor": ort,
            "n_skor": len(skorlar), "kaynaklar": kaynaklar, "yorum_sayisi": len(yorumlar),
            "ornek": ornek, "hatalar": hata, "platform": ["YouTube"] if yorumlar else []}


# ------------------------------------------------------------------ hokey / tenis (iki sonuçlu)
_SKOR_K = re.compile(r"(?<![\d.,:])(\d{1,2})\s?[-–:]\s?(\d{1,2})(?![\d.,:%])")


def taraftar_iki(ev, dep, baslama, spor):
    """Hokey/tenis yorumlarından kazanan oyu: {'ev': p veya None, 'n_kazanan': n, ...}"""
    try:
        yorumlar, kaynaklar = youtube_yorumlari(ev, dep, baslama, spor=spor)
        hata = []
    except Exception as e:
        yorumlar, kaynaklar, hata = [], [], [str(e)[:80]]
    kaz = {}
    for y in yorumlar:
        if sohbet.spam_mi(y["metin"]):
            continue
        n, kim = sohbet.norm(y["metin"]), y["kim"]
        ev_v, dep_v = _bahsediyor(ev, y["metin"]), _bahsediyor(dep, y["metin"])
        m = _SKOR_K.search(y["metin"])
        if m and not re.search(r"\b(dk|dakika|min|minute)\b", n):
            a, b = int(m.group(1)), int(m.group(2))
            if a != b and a <= 10 and b <= 10:
                if ev_v != dep_v:
                    kaz.setdefault(kim, ev_v)
                else:
                    kaz.setdefault(kim, a > b)
                continue
        if ev_v != dep_v and re.search(r"\b(kazanir|kazanacak|alir|alacak|yener|win|wins|to win)\b", n):
            kaz.setdefault(kim, ev_v)
    p = (sum(kaz.values()) + 1) / (len(kaz) + 2) if len(kaz) >= 5 else None
    return {"ev": p, "ust": None, "n_kazanan": len(kaz), "kaynaklar": kaynaklar,
            "yorum_sayisi": len(yorumlar), "hatalar": hata}
