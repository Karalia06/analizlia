"""The Odds API'den maç ve oran çekme."""
import os
import statistics
from datetime import datetime, timedelta, timezone
import requests

API = "https://api.the-odds-api.com/v4"
ANAHTAR = os.environ["ODDS_API_KEY"]

# Öncelik sırasına göre (üstteki ligler önce). Ücretsiz pakette günlük sorgu sınırı var.
LIGLER = {
    "soccer_turkey_super_league": "Türkiye Süper Lig",
    "soccer_uefa_champs_league": "Şampiyonlar Ligi",
    "soccer_uefa_europa_league": "Avrupa Ligi",
    "soccer_uefa_europa_conference_league": "Konferans Ligi",
    "soccer_epl": "İngiltere Premier Lig",
    "soccer_spain_la_liga": "İspanya La Liga",
    "soccer_italy_serie_a": "İtalya Serie A",
    "soccer_germany_bundesliga": "Almanya Bundesliga",
    "soccer_france_ligue_one": "Fransa Ligue 1",
    "soccer_netherlands_eredivisie": "Hollanda Eredivisie",
    "soccer_portugal_primeira_liga": "Portekiz Primeira Liga",
    "soccer_spain_copa_del_rey": "İspanya Kral Kupası",
    "soccer_italy_coppa_italia": "İtalya Kupası",
    "soccer_fa_cup": "İngiltere FA Cup",
    "soccer_england_efl_cup": "İngiltere Lig Kupası",
    "soccer_germany_dfb_pokal": "Almanya Kupası",
    "soccer_efl_champ": "İngiltere Championship",
    "soccer_belgium_first_div": "Belçika 1. Lig",
    "soccer_spl": "İskoçya Premiership",
    "soccer_greece_super_league": "Yunanistan Süper Lig",
    "soccer_germany_bundesliga2": "Almanya 2. Bundesliga",
    "soccer_france_ligue_two": "Fransa Ligue 2",
    "soccer_italy_serie_b": "İtalya Serie B",
    "soccer_spain_segunda_division": "İspanya La Liga 2",
    "soccer_austria_bundesliga": "Avusturya Bundesliga",
    "soccer_switzerland_superleague": "İsviçre Süper Lig",
    "soccer_denmark_superliga": "Danimarka Superliga",
    "soccer_saudi_arabia_pro_league": "Suudi Arabistan Pro Lig",
    "soccer_brazil_campeonato": "Brezilya Serie A",
    "soccer_argentina_primera_division": "Arjantin Primera",
}

# Ücretsiz paket: ayda 500 hak. Her lig sorgusu 2 hak (maç sonucu + alt/üst).
GUNLUK_BUTCE = int(os.environ.get("GUNLUK_BUTCE", "10"))

# Diğer sporlar: sadece kazanan pazarı (her lig sorgusu 1 hak)
DIGER_LIGLER = {
    "basketball_euroleague": ("Euroleague", "basketbol"),
    "basketball_nba": ("NBA", "basketbol"),
    "icehockey_nhl": ("NHL", "hokey"),
}
DIGER_BUTCE = int(os.environ.get("DIGER_BUTCE", "5"))
SPOR_ADI = {"futbol": "FUTBOL", "basketbol": "BASKETBOL", "hokey": "BUZ HOKEYİ", "tenis": "TENİS"}

# Keskin büroları öncelikli kullan (payları düşük, oranları daha doğru)
KESKIN = ["pinnacle", "betfair_ex_eu", "matchbook"]

kalan_hak = None


def _get(yol, **params):
    global kalan_hak
    params["apiKey"] = ANAHTAR
    r = requests.get(f"{API}{yol}", params=params, timeout=30)
    r.raise_for_status()
    if "x-requests-remaining" in r.headers:
        kalan_hak = r.headers["x-requests-remaining"]
    return r.json()


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


# İlk 9 lig "büyük lig" sayılır ve önce alınır (sıra LIGLER'deki gibi)
BUYUK_LIG_SAYISI = 9
KOMUT_PAYI = 3        # günlük, komutlar (/basketbol vb.) için ayrılan hak
KOTA_GUNU = int(os.environ.get("KOTA_YENILENME_GUNU", "3"))  # ücretsiz hak her ay bu gün yenilenir


def gunluk_butce():
    """Kalan hakkı, kota yenilenene kadar kalan günlere eşit böl."""
    try:
        _get("/sports")  # ücretsiz; kalan hakkı öğrenmek için
        kalan = int(kalan_hak)
    except Exception:
        return GUNLUK_BUTCE
    bugun = datetime.now(timezone.utc).date()
    yenilenme = bugun.replace(day=min(KOTA_GUNU, 28))
    if yenilenme <= bugun:
        yil, ay = (bugun.year + 1, 1) if bugun.month == 12 else (bugun.year, bugun.month + 1)
        yenilenme = yenilenme.replace(year=yil, month=ay)
    gun = max(1, (yenilenme - bugun).days)
    return max(6, min(40, kalan // gun - KOMUT_PAYI))


def gunun_maclari(saat=24, butce=None):
    """Önümüzdeki `saat` içindeki maçları oranlarıyla döndürür.

    Hak tasarrufu: 3+ maçı olan ligde maç sonucu + alt/üst (2 hak), az maçlı ligde
    sadece maç sonucu (1 hak). Önce büyük ligler, sonra en çok maçı olan ligler."""
    simdi = datetime.now(timezone.utc)
    bitis = simdi + timedelta(hours=saat)
    butce = butce if butce is not None else gunluk_butce()
    sayilar = {}
    for lig in LIGLER:  # events ücretsiz
        try:
            n = len(_get(f"/sports/{lig}/events",
                         commenceTimeFrom=_iso(simdi), commenceTimeTo=_iso(bitis)))
        except requests.HTTPError:
            continue
        if n:
            sayilar[lig] = n
    sira = list(LIGLER)
    buyuk = [l for l in sira[:BUYUK_LIG_SAYISI] if l in sayilar]
    diger = sorted((l for l in sira[BUYUK_LIG_SAYISI:] if l in sayilar),
                   key=lambda l: (-sayilar[l], sira.index(l)))
    maclar, harcanan = [], 0
    for lig in buyuk + diger:
        pazar = "h2h,totals" if sayilar[lig] >= 3 else "h2h"
        maliyet = pazar.count(",") + 1
        if harcanan + maliyet > butce:
            if harcanan + 1 <= butce:  # sığmıyorsa sadece maç sonucu
                pazar, maliyet = "h2h", 1
            else:
                break
        veri = _get(f"/sports/{lig}/odds", regions="eu", markets=pazar, oddsFormat="decimal",
                    commenceTimeFrom=_iso(simdi), commenceTimeTo=_iso(bitis))
        harcanan += maliyet
        for m in veri:
            mac = _isle(m)
            if mac:
                mac["spor"] = "futbol"
                mac["lig"] = LIGLER[lig]
                mac["lig_kodu"] = lig
                maclar.append(mac)
    print(f"futbol: {len(sayilar)} ligde {sum(sayilar.values())} maç var, "
          f"bütçe {butce}, harcanan {harcanan}, alınan {len(maclar)} maç")
    maclar.sort(key=lambda m: m["baslama"])
    return maclar


def _isle(m):
    ev, dep = m["home_team"], m["away_team"]
    ms, ust = [], {}
    en_iyi = {"MS 1": 0, "MS X": 0, "MS 2": 0}
    keskin_ms = None
    for b in m.get("bookmakers", []):
        for pz in b["markets"]:
            if pz["key"] == "h2h":
                o = {x["name"]: x["price"] for x in pz["outcomes"]}
                if ev in o and dep in o and "Draw" in o:
                    uc = (o[ev], o["Draw"], o[dep])
                    ms.append(uc)
                    if b["key"] in KESKIN and keskin_ms is None:
                        keskin_ms = uc
                    for ad, f in zip(("MS 1", "MS X", "MS 2"), uc):
                        en_iyi[ad] = max(en_iyi[ad], f)
            elif pz["key"] == "totals":
                o = {x["name"]: x for x in pz["outcomes"]}
                if "Over" in o and "Under" in o and o["Over"].get("point") == o["Under"].get("point"):
                    c = o["Over"]["point"]
                    ust.setdefault(c, []).append((o["Over"]["price"], o["Under"]["price"]))
    if len(ms) < 2:
        return None
    from model import payi_cikar
    if keskin_ms:
        p_ms, pay = payi_cikar(keskin_ms)
    else:
        olasiliklar = [payi_cikar(u)[0] for u in ms]
        p_ms = [statistics.median(x[i] for x in olasiliklar) for i in range(3)]
        s = sum(p_ms)
        p_ms = [x / s for x in p_ms]
        pay = statistics.median(payi_cikar(u)[1] for u in ms)
    cizgi = p_ust = None
    if ust:
        cizgi = max(ust, key=lambda c: len(ust[c]))
        p_ust = statistics.median(payi_cikar(u)[0][0] for u in ust[cizgi])
    return {
        "id": m["id"],
        "ev": ev, "dep": dep,
        "baslama": m["commence_time"],
        "p": p_ms, "pay": pay,
        "cizgi": cizgi, "p_ust": p_ust,
        "en_iyi_oran": en_iyi,
        "buro_sayisi": len(ms),
    }


def _tenis_turnuvalari():
    """Aktif tenis turnuvaları (/sports ücretsiz). Önce erkekler, sonra kadınlar."""
    try:
        sporlar = _get("/sports")
    except Exception:
        return {}
    t = [x for x in sporlar if x["key"].startswith("tennis_") and x["active"]
         and not x.get("has_outrights")]
    t.sort(key=lambda x: (not x["key"].startswith("tennis_atp"), x["key"]))
    return {x["key"]: (x["title"], "tenis") for x in t}


def diger_maclar(saat=24, spor=None):
    """Basketbol, hokey ve tenis maçları (iki sonuçlu: kim kazanır)."""
    simdi = datetime.now(timezone.utc)
    bitis = simdi + timedelta(hours=saat)
    ligler = {k: v for k, v in DIGER_LIGLER.items() if spor in (None, v[1])}
    if spor in (None, "tenis"):
        ligler.update(_tenis_turnuvalari())
    maclar, harcanan = [], 0
    for lig, (lig_adi, spor) in ligler.items():
        if harcanan + 1 > DIGER_BUTCE:
            break
        try:
            olaylar = _get(f"/sports/{lig}/events",
                           commenceTimeFrom=_iso(simdi), commenceTimeTo=_iso(bitis))
        except requests.HTTPError:
            continue
        if not olaylar:
            continue
        veri = _get(f"/sports/{lig}/odds", regions="eu", markets="h2h", oddsFormat="decimal",
                    commenceTimeFrom=_iso(simdi), commenceTimeTo=_iso(bitis))
        harcanan += 1
        for m in veri:
            mac = _isle_iki(m)
            if mac:
                mac.update(spor=spor, lig=lig_adi, lig_kodu=lig)
                maclar.append(mac)
    maclar.sort(key=lambda m: m["baslama"])
    return maclar


def _isle_iki(m):
    from model import payi_cikar
    ev, dep = m["home_team"], m["away_team"]
    ikili, keskin = [], None
    en_iyi = {"MS 1": 0, "MS 2": 0}
    for b in m.get("bookmakers", []):
        for pz in b["markets"]:
            if pz["key"] != "h2h":
                continue
            o = {x["name"]: x["price"] for x in pz["outcomes"]}
            if ev in o and dep in o and len(o) == 2:
                ik = (o[ev], o[dep])
                ikili.append(ik)
                if b["key"] in KESKIN and keskin is None:
                    keskin = ik
                en_iyi["MS 1"] = max(en_iyi["MS 1"], ik[0])
                en_iyi["MS 2"] = max(en_iyi["MS 2"], ik[1])
    if len(ikili) < 2:
        return None
    if keskin:
        p, pay = payi_cikar(keskin)
    else:
        ol = [payi_cikar(x)[0] for x in ikili]
        p = [statistics.median(x[i] for x in ol) for i in range(2)]
        s = sum(p)
        p = [x / s for x in p]
        pay = statistics.median(payi_cikar(x)[1] for x in ikili)
    return {"id": m["id"], "ev": ev, "dep": dep, "baslama": m["commence_time"],
            "p": p, "pay": pay, "en_iyi_oran": en_iyi, "buro_sayisi": len(ikili)}


def canli_oranlar(lig):
    """Bir ligde şu an oynanan maçların canlı oranları (2 hak)."""
    simdi = datetime.now(timezone.utc)
    veri = _get(f"/sports/{lig}/odds", regions="eu", markets="h2h,totals", oddsFormat="decimal",
                commenceTimeFrom=_iso(simdi - timedelta(hours=3)), commenceTimeTo=_iso(simdi))
    out = []
    for m in veri:
        mac = _isle(m)
        if mac:
            mac.update(spor="futbol", lig=LIGLER.get(lig, lig), lig_kodu=lig)
            out.append(mac)
    return out
