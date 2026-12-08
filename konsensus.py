"""Dış tahmin kaynaklarını toplayıp Analizlia ile karşılaştıran ortalama tahmin (/ortalama).

Kaynaklar (GitHub Actions'tan düz HTTP ile, kullanım koşullarına takılmadan alınabilenler):
  • Polymarket (gamma-api.polymarket.com, anahtarsız JSON): tahmin piyasası fiyatları.
    1/X/2, 2,5 Alt/Üst, KG Var/Yok. Fiyat = alış-satış ortası ≈ ihtimal.
  • ClubElo (clubelo.com/Fixtures): Elo puanına dayalı 1/X/2 yüzdeleri.
Analizlia: sabah analizindeki ihtimaller (bahis bürolarının marjı arındırılmış oranları + Poisson).

Yöntem: her kaynak ortak ihtimal vektörüne çevrilir, log-odds (logaritmik) havuzla birleştirilir.
  dış ortalama = Polymarket ⊕ ClubElo        (sitelerin ortalaması)
  ortak tahmin = Analizlia ⊕ dış ortalama      (nihai)
Ağırlıklar şimdilik sabit; kayitlar/ortalama_GÜN.json birikince isabete göre ayarlanabilir.
Forebet, Sofascore, Mackolik gibi siteler bot koruması / kullanım koşulları nedeniyle kullanılmıyor.
"""
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import requests

import sonuc

UA = {"User-Agent": "Mozilla/5.0 (compatible; AnalizliaBot/1.0; +https://t.me/AnalizliaBot)",
      "Accept-Encoding": "gzip"}
KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")

# Odds API lig kodu -> Polymarket seri numarası
POLY_SERI = {
    "soccer_turkey_super_league": 10292, "soccer_uefa_champs_league": 10204,
    "soccer_uefa_europa_league": 10209, "soccer_uefa_europa_conference_league": 10437,
    "soccer_epl": 10188, "soccer_spain_la_liga": 10193, "soccer_italy_serie_a": 10203,
    "soccer_germany_bundesliga": 10194, "soccer_france_ligue_one": 10195,
    "soccer_netherlands_eredivisie": 10286, "soccer_portugal_primeira_liga": 10330,
    "soccer_efl_champ": 10355, "soccer_germany_bundesliga2": 10670, "soccer_france_ligue_two": 10675,
    "soccer_spain_segunda_division": 10672, "soccer_austria_bundesliga": 11636,
    "soccer_switzerland_superleague": 12319, "soccer_denmark_superliga": 10363,
    "soccer_greece_super_league": 11457, "soccer_saudi_arabia_pro_league": 10361,
    "soccer_brazil_campeonato": 10359, "soccer_argentina_primera_division": 10312,
    "soccer_germany_dfb_pokal": 10317, "soccer_fa_cup": 10314, "soccer_italy_coppa_italia": 10287,
    "soccer_spain_copa_del_rey": 10316, "soccer_england_efl_cup": 10329,
}

# Ağırlıklar (araştırma önerisi; piyasa en güçlü tahmin edici, Elo tek boyutlu)
POLY_LIKIT, POLY_SIG = 20000, 2000      # $ likidite: üstü tam ağırlık, arası düşük, altı yok
W_DIS = {"polymarket": 0.65, "clubelo": 0.35}
W_ORTAK = {"analizlia": 0.55, "dis": 0.45}
KIRP = (0.02, 0.98)
HEDEF = 0.70                             # ortak tahmin seçerken hedeflenen ihtimal


# ------------------------------------------------------------------ yardımcılar
def _kirp(p):
    return min(KIRP[1], max(KIRP[0], p))


def havuz3(vektorler):
    """[(ağırlık, [p1, px, p2]), ...] -> log havuz (ağırlıklı geometrik ortalama, normalize)."""
    vektorler = [(w, v) for w, v in vektorler if v and w > 0]
    if not vektorler:
        return None
    top_w = sum(w for w, _ in vektorler)
    ham = [math.exp(sum(w / top_w * math.log(_kirp(v[i])) for w, v in vektorler)) for i in range(3)]
    s = sum(ham)
    return [x / s for x in ham]


def havuz2(degerler):
    """[(ağırlık, p), ...] -> logit ortalaması."""
    degerler = [(w, p) for w, p in degerler if p is not None and w > 0]
    if not degerler:
        return None
    top_w = sum(w for w, _ in degerler)
    z = sum(w / top_w * math.log(_kirp(p) / (1 - _kirp(p))) for w, p in degerler)
    return 1 / (1 + math.exp(-z))


def _zaman(t):
    t = t.strip().replace(" ", "T").replace("Z", "+00:00")
    if re.search(r"[+-]\d\d$", t):
        t += ":00"
    d = datetime.fromisoformat(t)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def eslesir_mi(mac, aday, saat=3):
    if abs((_zaman(mac["baslama"]) - aday["baslama"]).total_seconds()) > saat * 3600:
        return False
    return min(sonuc.benzerlik(mac["ev"], aday["ev"]), sonuc.benzerlik(mac["dep"], aday["dep"])) >= 0.6


# ------------------------------------------------------------------ Polymarket
def _orta(m):
    try:
        a, b = float(m.get("bestBid") or 0), float(m.get("bestAsk") or 0)
        if a > 0 and b > 0 and b - a <= 0.10:
            return (a + b) / 2
        return float(json.loads(m.get("outcomePrices") or "[]")[0])
    except (ValueError, IndexError, TypeError):
        return None


def polymarket(lig_kodlari, saat=40):
    """Önümüzdeki `saat` içindeki maçlar: [{ev, dep, baslama, p, p_ust25, p_kg, likidite, kaynak}]."""
    simd = datetime.now(timezone.utc)
    a, b = simd - timedelta(hours=3), simd + timedelta(hours=saat + 3)
    gruplar = {}
    for lig in sorted(set(lig_kodlari)):
        seri = POLY_SERI.get(lig)
        if not seri:
            continue
        for ofset in (0, 100, 200):
            try:
                r = requests.get("https://gamma-api.polymarket.com/events", headers=UA, timeout=25,
                                 params={"series_id": seri, "closed": "false", "limit": 100,
                                         "offset": ofset, "end_date_min": a.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                         "end_date_max": b.strftime("%Y-%m-%dT%H:%M:%SZ")})
                r.raise_for_status()
                olaylar = r.json()
            except Exception as e:
                print("polymarket hatası", lig, e, file=sys.stderr)
                break
            for e in olaylar if isinstance(olaylar, list) else []:
                kok = re.sub(r"-(more-markets|total-corners|halftime-result|exact-score|first-to-score|"
                             r"player-props)$", "", e.get("slug", ""))
                gruplar.setdefault(kok, []).append(e)
            if not isinstance(olaylar, list) or len(olaylar) < 100:
                break
    out = []
    for kok, olaylar in gruplar.items():
        ana = next((e for e in olaylar if e.get("slug") == kok), None)
        if not ana or " vs. " not in ana.get("title", ""):
            continue
        ml = [m for m in ana.get("markets", []) if m.get("sportsMarketType") == "moneyline"]
        if len(ml) != 3:
            continue
        ev, dep = [x.strip() for x in ana["title"].split(" vs. ", 1)]
        fiyat = {}
        for m in ml:
            g = (m.get("groupItemTitle") or "").strip()
            fiyat["X" if g.lower().startswith("draw") else "1" if g == ev else "2" if g == dep else g] = _orta(m)
        if not all(fiyat.get(k) for k in ("1", "X", "2")):
            continue
        s = fiyat["1"] + fiyat["X"] + fiyat["2"]
        bas = ml[0].get("gameStartTime") or ana.get("endDate")
        kayit = {"kaynak": "polymarket", "ev": ev, "dep": dep, "baslama": _zaman(bas),
                 "p": [fiyat["1"] / s, fiyat["X"] / s, fiyat["2"] / s],
                 "likidite": float(ana.get("liquidity") or 0), "p_ust25": None, "p_kg": None}
        diger = next((e for e in olaylar if e.get("slug", "").endswith("more-markets")), None)
        for m in (diger or {}).get("markets", []):
            t = m.get("sportsMarketType")
            if t == "totals" and str(m.get("line")) in ("2.5", "2.50"):
                kayit["p_ust25"] = _orta(m)
            elif t == "both_teams_to_score":
                kayit["p_kg"] = _orta(m)
        out.append(kayit)
    return out


# ------------------------------------------------------------------ ClubElo
def clubelo():
    """clubelo.com/Fixtures sayfasından [{ev, dep, baslama, p}]."""
    try:
        r = requests.get("https://clubelo.com/Fixtures", headers=UA, timeout=30)
        r.raise_for_status()
        s = r.text
    except Exception as e:
        print("clubelo hatası", e, file=sys.stderr)
        return []
    s = s[s.find('<a href="/Fixtures">'):]
    out = []
    for blok in re.split(r'<td colspan="2" rowspan="2" data-live-status-game-id="', s)[1:]:
        try:
            t = re.search(r"data-utc-time='([^']+)'", blok).group(1)
            takim = re.findall(r'<span class="min641">([^<]+)</span>', blok)
            yuzde = [float(x) for x in re.findall(r'<span class="min1081">([\d.]+)</span><span class="max1080">', blok)]
            if len(takim) < 2 or len(yuzde) < 2:
                continue
            p1, px = yuzde[0] / 100, yuzde[1] / 100
            if not (0 < p1 < 1 and 0 < px < 1 and p1 + px < 1):
                continue
            out.append({"kaynak": "clubelo", "ev": takim[0].strip(), "dep": takim[1].strip(),
                        "baslama": _zaman(t), "p": [p1, px, 1 - p1 - px]})
        except Exception:
            continue
    return out


# ------------------------------------------------------------------ birleştirme
SECENEK_ADI = {"1": "MS 1", "X": "MS X", "2": "MS 2", "1X": "Çifte Şans 1-X", "X2": "Çifte Şans X-2",
               "12": "Çifte Şans 1-2", "U": "2,5 Üst", "A": "2,5 Alt", "KV": "KG Var", "KY": "KG Yok"}


def _secenekler(p, p_ust, p_kg):
    d = {"1": p[0], "X": p[1], "2": p[2], "1X": p[0] + p[1], "X2": p[1] + p[2], "12": p[0] + p[2]}
    if p_ust is not None:
        d["U"], d["A"] = p_ust, 1 - p_ust
    if p_kg is not None:
        d["KV"], d["KY"] = p_kg, 1 - p_kg
    return d


def _ad_to_anahtar(metin):
    for k, v in SECENEK_ADI.items():
        if metin == v:
            return k
    return None


def analiz_et(mac, poly, elo):
    """Tek maç: kaynakları eşleştir, dış ortalama ve ortak tahmin üret."""
    pz = mac.get("pazarlar", {})
    a_p = mac["p"]
    a_ust, a_kg = pz.get("2,5 Üst"), pz.get("KG Var")
    pm = next((x for x in poly if eslesir_mi(mac, x)), None)
    el = next((x for x in elo if eslesir_mi(mac, x)), None)
    w_poly = 0.0
    if pm:
        w_poly = W_DIS["polymarket"] if pm["likidite"] >= POLY_LIKIT else (
            W_DIS["polymarket"] * 0.3 if pm["likidite"] >= POLY_SIG else 0.0)
    w_elo = W_DIS["clubelo"] if el else 0.0
    if not w_poly and not w_elo:
        return None
    dis_p = havuz3([(w_poly, pm and pm["p"]), (w_elo, el and el["p"])])
    dis_ust = pm["p_ust25"] if w_poly else None
    dis_kg = pm["p_kg"] if w_poly else None
    ort_p = havuz3([(W_ORTAK["analizlia"], a_p), (W_ORTAK["dis"], dis_p)])
    ort_ust = havuz2([(W_ORTAK["analizlia"], a_ust), (W_ORTAK["dis"], dis_ust)])
    ort_kg = havuz2([(W_ORTAK["analizlia"], a_kg), (W_ORTAK["dis"], dis_kg)])
    sec = _secenekler(ort_p, ort_ust, ort_kg)
    # önce tek sonuç / gol pazarları (%58+), yoksa çifte şans 1-X / X2 (1-2 pratikte işe yaramaz)
    tekil = [(k, p) for k, p in sec.items() if k in ("1", "X", "2", "U", "A", "KV", "KY") and 0.58 <= p <= 0.92]
    cifte = [(k, p) for k, p in sec.items() if k in ("1X", "X2") and 0.62 <= p <= 0.88]
    adaylar = tekil or cifte
    if adaylar:
        k, p = min(adaylar, key=lambda x: abs(x[1] - HEDEF))
        ortak = {"anahtar": k, "metin": SECENEK_ADI[k], "p": p}
    else:
        ortak = None
    # Analizlia'nın kendi seçimi ortalamada ne durumda?
    a_sec = None
    ak = _ad_to_anahtar(mac.get("secim_metin") or mac.get("secim") or "")
    if ak and ak in sec:
        a_kendi = _secenekler(a_p, a_ust, a_kg).get(ak)
        a_sec = {"metin": SECENEK_ADI[ak], "p_analizlia": a_kendi, "p_ortak": sec[ak],
                 "p_dis": _secenekler(dis_p, dis_ust, dis_kg).get(ak)}
    yayilim = max(abs(a_p[i] - dis_p[i]) for i in range(3))
    return {"id": mac["id"], "ev": mac["ev"], "dep": mac["dep"], "baslama": mac["baslama"],
            "lig": mac.get("lig", ""), "lig_kodu": mac.get("lig_kodu"), "pay": mac.get("pay"),
            "analizlia": {"p": a_p, "ust": a_ust, "kg": a_kg},
            "polymarket": pm and {"p": pm["p"], "ust": pm["p_ust25"], "kg": pm["p_kg"],
                                  "likidite": pm["likidite"], "agirlik": w_poly},
            "clubelo": el and {"p": el["p"]},
            "dis": {"p": dis_p, "ust": dis_ust, "kg": dis_kg},
            "ortak": {"p": ort_p, "ust": ort_ust, "kg": ort_kg},
            "ortak_tahmin": ortak, "analizlia_secimi": a_sec, "fark": yayilim}


def gunun_ortalamasi(gun=None):
    """Bugünün sabah analizindeki, henüz başlamamış futbol maçları için ortalama tahminler."""
    gun = gun or datetime.now(timezone(timedelta(hours=3))).date().isoformat()
    yol = os.path.join(KAYIT, f"{gun}.json")
    if not os.path.exists(yol):
        return None, "Bugünün sabah analizi henüz yok."
    with open(yol, encoding="utf-8") as fh:
        tum = json.load(fh).get("tum", [])
    simd = datetime.now(timezone.utc)
    maclar = [m for m in tum if m.get("spor", "futbol") == "futbol" and m.get("p")
              and _zaman(m["baslama"]) > simd]
    if not maclar:
        return [], "Bugün analiz edilen maçların hepsi başlamış."
    poly = polymarket([m.get("lig_kodu") for m in maclar])
    elo = clubelo()
    print(f"ortalama: {len(maclar)} maç, polymarket {len(poly)}, clubelo {len(elo)}", file=sys.stderr)
    sonuclar = [x for x in (analiz_et(m, poly, elo) for m in maclar) if x]
    sonuclar.sort(key=lambda x: x["baslama"])
    try:
        os.makedirs(KAYIT, exist_ok=True)
        with open(os.path.join(KAYIT, f"ortalama_{gun}.json"), "w", encoding="utf-8") as fh:
            json.dump({"zaman": simd.isoformat(), "maclar": sonuclar}, fh, ensure_ascii=False, indent=1)
    except OSError as e:
        print("ortalama kaydı yazılamadı", e, file=sys.stderr)
    bilgi = (f"{len(maclar)} maçın {len(sonuclar)} tanesi dış kaynaklarda bulundu "
             f"(Polymarket {sum(1 for x in sonuclar if x['polymarket'] and x['polymarket']['agirlik'])}, "
             f"ClubElo {sum(1 for x in sonuclar if x['clubelo'])}).")
    return sonuclar, bilgi


# ------------------------------------------------------------------ Telegram metni
def _y(p):
    return "  –" if p is None else f"{p * 100:3.0f}"


def mesajlar(sonuclar, tr_saat):
    """Maç başına satırlar; Telegram 4096 sınırı için parçalara bölünmüş HTML metinler."""
    import html
    parcalar, simdiki = [], ""
    for x in sonuclar:
        saat = _zaman(x["baslama"]).astimezone(tr_saat)
        satir = [f"⚖️ <b>{html.escape(x['ev'])} – {html.escape(x['dep'])}</b> · {saat:%H:%M} · "
                 f"{html.escape(x['lig'])}"]
        tablo = ["Kaynak       1   X   2  2,5Ü  KG"]

        def ekle(ad, d):
            tablo.append(f"{ad:<10} {_y(d['p'][0])} {_y(d['p'][1])} {_y(d['p'][2])}  {_y(d.get('ust'))} {_y(d.get('kg'))}")
        ekle("Analizlia", x["analizlia"])
        if x["polymarket"] and x["polymarket"]["agirlik"]:
            ekle("Polymarket", x["polymarket"])
        if x["clubelo"]:
            ekle("ClubElo", x["clubelo"])
        ekle("Ortalama", x["ortak"])
        satir.append("<pre>" + html.escape("\n".join(tablo)) + "</pre>")
        if x["ortak_tahmin"]:
            o = x["ortak_tahmin"]
            satir.append(f"★ <b>Ortak tahmin: {o['metin']}</b> · %{o['p'] * 100:.0f}")
        a = x["analizlia_secimi"]
        if a and a["p_dis"] is not None:
            fark = (a["p_dis"] - a["p_analizlia"]) * 100
            isaret = "✅ siteler de aynı görüşte" if abs(fark) < 5 else (
                "🟡 siteler biraz farklı" if abs(fark) < 10 else "⚠️ siteler belirgin farklı")
            satir.append(f"Analizlia'nın seçimi {a['metin']}: Analizlia %{a['p_analizlia'] * 100:.0f} · "
                         f"siteler %{a['p_dis'] * 100:.0f} · ortalama %{a['p_ortak'] * 100:.0f} — {isaret}")
        if x["fark"] >= 0.10:
            satir.append("⚠️ Kaynaklar maç sonucunda 10 puandan fazla ayrışıyor: kadro/sakatlık haberini kontrol et.")
        if x["polymarket"] and not x["polymarket"]["agirlik"]:
            satir.append("<i>Polymarket'te var ama likidite çok düşük, hesaba katılmadı.</i>")
        blok = "\n".join(satir) + "\n\n"
        if len(simdiki) + len(blok) > 3800:
            parcalar.append(simdiki)
            simdiki = ""
        simdiki += blok
    if simdiki:
        parcalar.append(simdiki)
    return parcalar


def kupon_maclari(sonuclar):
    """Ortak tahminlerden kupon kartı için maç kayıtları (kupon.olustur / kart.kuponlar biçimi)."""
    out = []
    for x in sonuclar:
        o = x["ortak_tahmin"]
        if not o:
            continue
        out.append({"id": x["id"], "ev": x["ev"], "dep": x["dep"], "baslama": x["baslama"],
                    "lig_kodu": x["lig_kodu"], "pay": x["pay"], "spor": "futbol",
                    "secim": o["metin"], "secim_metin": o["metin"], "ihtimal": o["p"],
                    "guven": "GÜÇLÜ" if o["p"] >= 0.70 else "ORTA"})
    return out


# ================================================================== BASKETBOL
POLY_SERI_BASKET = {"basketball_nba": 10345, "basketball_euroleague": 10371, "icehockey_nhl": 10346}


def _seri_iki(lig):
    """İki sonuçlu sporlar (basketbol, hokey, tenis) için Polymarket seri numarası."""
    if lig in POLY_SERI_BASKET:
        return POLY_SERI_BASKET[lig]
    if (lig or "").startswith("tennis_atp"):
        return 10365
    if (lig or "").startswith("tennis_wta"):
        return 10366
    return None


def _norm_ust(cizgi, mu, sigma):
    from scipy.stats import norm
    return float(1 - norm.cdf((cizgi - mu) / sigma))


def polymarket_basket(lig_kodlari, saat=30):
    """[{takimlar: (A, B), p_a, toplamlar: [(çizgi, p_üst)], likidite, baslama}]"""
    simd = datetime.now(timezone.utc)
    a, b = simd - timedelta(hours=3), simd + timedelta(hours=saat + 3)
    out = []
    for lig in sorted(set(lig_kodlari)):
        seri = _seri_iki(lig)
        if not seri:
            continue
        try:
            r = requests.get("https://gamma-api.polymarket.com/events", headers=UA, timeout=30,
                             params={"series_id": seri, "closed": "false", "limit": 100,
                                     "end_date_min": a.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                     "end_date_max": b.strftime("%Y-%m-%dT%H:%M:%SZ")})
            r.raise_for_status()
            olaylar = r.json()
        except Exception as e:
            print("polymarket basketbol hatası", lig, e, file=sys.stderr)
            continue
        for e in olaylar if isinstance(olaylar, list) else []:
            ml = [m for m in e.get("markets", []) if m.get("sportsMarketType") == "moneyline"]
            if len(ml) != 1:
                continue
            try:
                ad = json.loads(ml[0].get("outcomes") or "[]")
            except ValueError:
                continue
            p_a = _orta(ml[0])
            if len(ad) != 2 or p_a is None:
                continue
            toplamlar = []
            for m in e["markets"]:
                if m.get("sportsMarketType") == "totals" and m.get("line") is not None:
                    p = _orta(m)
                    if p is not None and 0.03 < p < 0.97:
                        toplamlar.append((float(m["line"]), p))
            bas = ml[0].get("gameStartTime") or e.get("endDate")
            out.append({"kaynak": "polymarket", "takimlar": (ad[0], ad[1]), "p_a": p_a,
                        "toplamlar": toplamlar, "likidite": float(e.get("liquidity") or 0),
                        "baslama": _zaman(bas)})
    return out


def analiz_et_basket(mac, poly):
    """Basketbol maçı: Analizlia (normal dağılım modeli) ⊕ Polymarket."""
    import basketbol
    sig_t = basketbol.LIG.get(mac.get("lig_kodu"), ("", 12, 17))[2]
    cizgi = mac.get("toplam_cizgi") or mac.get("toplam_ort")
    a_ev = mac["p_ev"]
    a_ust = _norm_ust(cizgi, mac["toplam_ort"], sig_t) if cizgi else None
    pm, ev_a = None, True
    for x in poly:
        if abs((_zaman(mac["baslama"]) - x["baslama"]).total_seconds()) > 3 * 3600:
            continue
        A, B = x["takimlar"]
        if min(sonuc.benzerlik(mac["ev"], A), sonuc.benzerlik(mac["dep"], B)) >= 0.6:
            pm, ev_a = x, True
            break
        if min(sonuc.benzerlik(mac["ev"], B), sonuc.benzerlik(mac["dep"], A)) >= 0.6:
            pm, ev_a = x, False
            break
    if not pm:
        return None
    w = W_DIS["polymarket"] if pm["likidite"] >= POLY_LIKIT else (
        W_DIS["polymarket"] * 0.3 if pm["likidite"] >= POLY_SIG else 0.0)
    if not w:
        return None
    p_ev = pm["p_a"] if ev_a else 1 - pm["p_a"]
    p_ust = None
    if pm["toplamlar"] and cizgi:
        # Polymarket'in en yakın çizgisinden ortalamayı çıkar, bizim çizgideki ihtimali hesapla
        from scipy.stats import norm
        L, p = min(pm["toplamlar"], key=lambda t: abs(t[0] - cizgi))
        mu = L + sig_t * float(norm.ppf(min(0.97, max(0.03, p))))
        p_ust = _norm_ust(cizgi, mu, sig_t)
    o_ev = havuz2([(W_ORTAK["analizlia"], a_ev), (W_ORTAK["dis"], p_ev)])
    o_ust = havuz2([(W_ORTAK["analizlia"], a_ust), (W_ORTAK["dis"], p_ust)])
    c = str(cizgi).replace(".", ",")
    sec = {f"{mac['ev']} kazanır": o_ev, f"{mac['dep']} kazanır": 1 - o_ev}
    if o_ust is not None:
        sec[f"Toplam {c} Üst"], sec[f"Toplam {c} Alt"] = o_ust, 1 - o_ust
    adaylar = [(k, p) for k, p in sec.items() if 0.58 <= p <= 0.92]
    ortak = None
    if adaylar:
        k, p = min(adaylar, key=lambda x: abs(x[1] - HEDEF))
        ortak = {"metin": k, "p": p}
    a_sec = None
    sm = mac.get("secim_metin") or ""
    if sm in sec:
        kendi = {f"{mac['ev']} kazanır": a_ev, f"{mac['dep']} kazanır": 1 - a_ev}
        if a_ust is not None:
            kendi[f"Toplam {c} Üst"], kendi[f"Toplam {c} Alt"] = a_ust, 1 - a_ust
        dis = {f"{mac['ev']} kazanır": p_ev, f"{mac['dep']} kazanır": 1 - p_ev}
        if p_ust is not None:
            dis[f"Toplam {c} Üst"], dis[f"Toplam {c} Alt"] = p_ust, 1 - p_ust
        a_sec = {"metin": sm, "p_analizlia": kendi.get(sm), "p_dis": dis.get(sm), "p_ortak": sec[sm]}
    return {"id": mac["id"], "ev": mac["ev"], "dep": mac["dep"], "baslama": mac["baslama"],
            "lig": mac.get("lig", ""), "lig_kodu": mac.get("lig_kodu"), "spor": "basketbol",
            "cizgi": cizgi, "sigma": sig_t,
            "analizlia": {"ev": a_ev, "ust": a_ust}, "polymarket": {"ev": p_ev, "ust": p_ust,
                                                                     "likidite": pm["likidite"]},
            "ortak": {"ev": o_ev, "ust": o_ust}, "ortak_tahmin": ortak, "analizlia_secimi": a_sec,
            "fark": abs(a_ev - p_ev)}


def basket_ortalamasi(maclar):
    simd = datetime.now(timezone.utc)
    maclar = [m for m in maclar if m.get("p_ev") is not None and _zaman(m["baslama"]) > simd]
    if not maclar:
        return [], "Önümüzdeki 24 saatte analiz edilmiş basketbol maçı yok."
    poly = polymarket_basket([m.get("lig_kodu") for m in maclar])
    sonuclar = sorted((x for x in (analiz_et_basket(m, poly) for m in maclar) if x),
                      key=lambda x: x["baslama"])
    return sonuclar, f"{len(maclar)} basketbol maçının {len(sonuclar)} tanesi Polymarket'te bulundu."


def mesajlar_basket(sonuclar, tr_saat):
    import html
    parcalar, simdiki = [], ""
    for x in sonuclar:
        saat = _zaman(x["baslama"]).astimezone(tr_saat)
        c = str(x["cizgi"]).replace(".", ",")
        tablo = [f"Kaynak      Ev  Dep  {c} Üst"]
        for ad, d in (("Analizlia", x["analizlia"]), ("Polymarket", x["polymarket"]), ("Ortalama", x["ortak"])):
            tablo.append(f"{ad:<10} {_y(d['ev'])} {_y(1 - d['ev'])}   {_y(d.get('ust'))}")
        satir = [f"🏀 <b>{html.escape(x['ev'])} – {html.escape(x['dep'])}</b> · {saat:%H:%M} · {html.escape(x['lig'])}",
                 "<pre>" + html.escape("\n".join(tablo)) + "</pre>"]
        if x["ortak_tahmin"]:
            satir.append(f"★ <b>Ortak tahmin: {html.escape(x['ortak_tahmin']['metin'])}</b> · "
                         f"%{x['ortak_tahmin']['p'] * 100:.0f}")
        a = x["analizlia_secimi"]
        if a and a["p_dis"] is not None:
            fark = (a["p_dis"] - a["p_analizlia"]) * 100
            isaret = "✅ siteler de aynı görüşte" if abs(fark) < 5 else (
                "🟡 siteler biraz farklı" if abs(fark) < 10 else "⚠️ siteler belirgin farklı")
            satir.append(f"Analizlia'nın seçimi {html.escape(a['metin'])}: Analizlia %{a['p_analizlia'] * 100:.0f} · "
                         f"Polymarket %{a['p_dis'] * 100:.0f} · ortalama %{a['p_ortak'] * 100:.0f} — {isaret}")
        if x["fark"] >= 0.10:
            satir.append("⚠️ Kaynaklar kazananda 10 puandan fazla ayrışıyor: sakatlık/kadro haberini kontrol et.")
        blok = "\n".join(satir) + "\n\n"
        if len(simdiki) + len(blok) > 3800:
            parcalar.append(simdiki)
            simdiki = ""
        simdiki += blok
    if simdiki:
        parcalar.append(simdiki)
    return parcalar


def kupon_maclari_basket(sonuclar):
    return [{"id": x["id"], "ev": x["ev"], "dep": x["dep"], "baslama": x["baslama"],
             "lig_kodu": x["lig_kodu"], "pay": None, "spor": "basketbol",
             "secim": x["ortak_tahmin"]["metin"], "secim_metin": x["ortak_tahmin"]["metin"],
             "ihtimal": x["ortak_tahmin"]["p"], "guven": "GÜÇLÜ" if x["ortak_tahmin"]["p"] >= 0.70 else "ORTA"}
            for x in sonuclar if x["ortak_tahmin"]]



def iki_eslestir(mac, poly):
    """Hokey/tenis: Polymarket'teki kazanan ihtimali (ev sahibi / ilk oyuncu için) ya da None."""
    for x in poly:
        if abs((_zaman(mac["baslama"]) - x["baslama"]).total_seconds()) > 3 * 3600:
            continue
        A, B = x["takimlar"]
        w = W_DIS["polymarket"] if x["likidite"] >= POLY_LIKIT else (
            W_DIS["polymarket"] * 0.3 if x["likidite"] >= POLY_SIG else 0.0)
        if not w:
            continue
        if min(sonuc.benzerlik(mac["ev"], A), sonuc.benzerlik(mac["dep"], B)) >= 0.6:
            return x["p_a"]
        if min(sonuc.benzerlik(mac["ev"], B), sonuc.benzerlik(mac["dep"], A)) >= 0.6:
            return 1 - x["p_a"]
    return None
