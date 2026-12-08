"""YouTube ve Reddit yorumlarından taraftar tahminleri (/yorumlar).

Resmi API'lerle, herkese açık içerik okunur:
  • YouTube Data API v3 (YOUTUBE_API_KEY): maç önü / tahmin videoları ve yorumları.
    Kota: günlük 10.000 birim; video araması 100, yorum sayfası 1 birim. Maç başına ≈ 105 birim.
  • Reddit API (REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET; "script" türü uygulama, salt okuma):
    r/superlig, r/soccer ve takım subredditlerindeki maç konuları.
Instagram/Facebook kullanılmıyor: Meta API'si başka hesapların gönderi yorumlarına erişim vermiyor,
kazıma kullanım koşullarına aykırı.

Yorumlardan çıkarılanlar: skor tahminleri (2-1), "X kazanır", "ms 1/x/2", "2.5 üst/alt",
"kg var/yok", İngilizce "over 2.5", "btts", "X to win". Taraftar görüşü yanlıdır (kendi takımına
oy verir); /ortalama'ya katılmaz, yanında karşılaştırma olarak gösterilir.
"""
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

import sohbet
import sonuc

YT_ANAHTAR = os.environ.get("YOUTUBE_API_KEY", "")
RD_ID = os.environ.get("REDDIT_CLIENT_ID", "")
RD_SIR = os.environ.get("REDDIT_CLIENT_SECRET", "")
RD_UA = "python:analizlia:1.0 (Telegram tahmin botu, salt okuma)"
YT_VIDEO, YT_SAYFA = 3, 2           # maç başına en fazla 3 video × 2 sayfa (200) yorum
SUBLAR_GENEL = ["superlig", "soccer"]
TAKIM_SUB = {"galatasaray": "galatasaray", "fenerbahce": "fenerbahce", "besiktas": "besiktas",
             "trabzonspor": "trabzonspor", "arsenal": "Gunners", "liverpool": "LiverpoolFC",
             "manchester united": "reddevils", "manchester city": "MCFC", "chelsea": "chelseafc",
             "tottenham": "coys", "barcelona": "Barca", "real madrid": "realmadrid",
             "bayern": "fcbayern", "juventus": "Juve", "inter": "FCInterMilan", "ac milan": "ACMilan"}


def anahtarlar_var():
    return {"youtube": bool(YT_ANAHTAR), "reddit": bool(RD_ID and RD_SIR)}


# ------------------------------------------------------------------ YouTube
def _yt(yol, **p):
    p["key"] = YT_ANAHTAR
    r = requests.get(f"https://www.googleapis.com/youtube/v3/{yol}", params=p, timeout=20)
    if r.status_code == 403:
        raise RuntimeError("YouTube kotası doldu ya da anahtar geçersiz")
    r.raise_for_status()
    return r.json()


def youtube_yorumlari(ev, dep, baslama):
    """Maçla ilgili son 4 günde yüklenmiş videolardan (video başlığı, yorumlar) listesi."""
    if not YT_ANAHTAR:
        return [], []
    once = (baslama - timedelta(days=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ara = _yt("search", part="snippet", type="video", maxResults=8, order="relevance",
              q=f"{ev} {dep} tahmin", publishedAfter=once, relevanceLanguage="tr")
    videolar = []
    for v in ara.get("items", []):
        baslik = v["snippet"]["title"]
        # başlıkta iki takımdan en az biri geçmeli (alakasız videoları ele)
        if max(sonuc.benzerlik(ev, baslik), sonuc.benzerlik(dep, baslik)) < 0.6 and not (
                _gecer(ev, baslik) or _gecer(dep, baslik)):
            continue
        videolar.append((v["id"]["videoId"], baslik))
        if len(videolar) >= YT_VIDEO:
            break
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


# ------------------------------------------------------------------ Reddit
_rd_token = {"t": "", "bitis": 0}


def _rd_tok():
    if time.time() < _rd_token["bitis"] - 60:
        return _rd_token["t"]
    r = requests.post("https://www.reddit.com/api/v1/access_token", auth=(RD_ID, RD_SIR),
                      data={"grant_type": "client_credentials"}, headers={"User-Agent": RD_UA}, timeout=20)
    r.raise_for_status()
    d = r.json()
    _rd_token.update(t=d["access_token"], bitis=time.time() + d.get("expires_in", 3600))
    return _rd_token["t"]


def _rd(yol, **p):
    r = requests.get(f"https://oauth.reddit.com{yol}", params=p, timeout=20,
                     headers={"User-Agent": RD_UA, "Authorization": f"bearer {_rd_tok()}"})
    r.raise_for_status()
    return r.json()


def reddit_yorumlari(ev, dep, baslama):
    if not (RD_ID and RD_SIR):
        return [], []
    sublar = list(SUBLAR_GENEL)
    for ad in (ev, dep):
        n = sohbet.norm(ad)
        sublar += [s for k, s in TAKIM_SUB.items() if k in n]
    konular, yorumlar = [], []
    for sub in dict.fromkeys(sublar):
        try:
            d = _rd(f"/r/{sub}/search", q=f"{sohbet.norm(ev).split()[0]} {sohbet.norm(dep).split()[0]}",
                    restrict_sr=1, sort="new", t="week", limit=10)
        except requests.HTTPError:
            continue
        for p in d.get("data", {}).get("children", []):
            p = p["data"]
            baslik = p.get("title", "")
            if not (_gecer(ev, baslik) and _gecer(dep, baslik)):
                continue
            konular.append((sub, p["id"], baslik))
            break
    for sub, pid, baslik in konular[:3]:
        try:
            d = _rd(f"/r/{sub}/comments/{pid}", limit=300, depth=1, sort="top")
        except requests.HTTPError:
            continue
        for c in d[1]["data"]["children"] if len(d) > 1 else []:
            c = c.get("data", {})
            if c.get("body"):
                yorumlar.append({"kim": "rd:" + c.get("author", ""), "metin": c["body"],
                                 "kaynak": "Reddit", "begeni": c.get("score", 0)})
    return yorumlar, [f"r/{s}: {b}" for s, _, b in konular[:3]]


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
    for f in (youtube_yorumlari, reddit_yorumlari):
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
