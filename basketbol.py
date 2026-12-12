"""Basketbol: kazanır, handikap, toplam sayı alt/üst seçenekleri (maç öncesi ve canlı).

Fark (ev - dep) ve toplam sayı normal dağılımla modellenir:
- ortalamalar piyasa çizgilerinden (handikap ve toplam) ve o çizgideki ihtimalden çıkar,
- sapma lig tipine göre sabit; canlıda kalan sürenin kareköküyle küçülür.
"""
import math
import os
import statistics
from datetime import datetime, timedelta, timezone

import requests
from scipy.stats import norm

import veri
from model import payi_cikar

LIG = {
    #                          ad            fark σ  toplam σ  dakika  maç süresi (dk, duvar saati)
    "basketball_nba": ("NBA", 12.5, 17.0, 48, 140),
    "basketball_euroleague": ("Euroleague", 11.0, 15.0, 40, 115),
}
ESPN_KOD = {"basketball_nba": "basketball/nba"}


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _medyan(x):
    return statistics.median(x) if x else None


def oranlar(lig, canli=False):
    """Maç öncesi (önümüzdeki 24 saat) ya da canlı maçların oranları. 3 hak."""
    simdi = datetime.now(timezone.utc)
    if canli:
        a, b = simdi - timedelta(hours=4), simdi
    else:
        a, b = simdi, simdi + timedelta(hours=24)
    veri_ = veri._get(f"/sports/{lig}/odds", regions="eu", markets="h2h,spreads,totals",
                      oddsFormat="decimal", commenceTimeFrom=_iso(a), commenceTimeTo=_iso(b))
    out = []
    for e in veri_:
        m = _isle(e)
        if m:
            m.update(lig_kodu=lig, lig=LIG[lig][0], spor="basketbol")
            out.append(m)
    return out


def _isle(e):
    ev, dep = e["home_team"], e["away_team"]
    ml, spr, tot = [], [], {}
    keskin_ml = None
    for b in e.get("bookmakers", []):
        for pz in b["markets"]:
            o = {x["name"]: x for x in pz["outcomes"]}
            if pz["key"] == "h2h" and ev in o and dep in o:
                ik = (o[ev]["price"], o[dep]["price"])
                ml.append(ik)
                if b["key"] in veri.KESKIN and keskin_ml is None:
                    keskin_ml = ik
            elif pz["key"] == "spreads" and ev in o and dep in o and o[ev].get("point") is not None:
                p_kapsar = payi_cikar((o[ev]["price"], o[dep]["price"]))[0][0]
                spr.append((o[ev]["point"], p_kapsar))
            elif pz["key"] == "totals" and "Over" in o and "Under" in o:
                c = o["Over"].get("point")
                if c is not None:
                    tot.setdefault(c, []).append(payi_cikar((o["Over"]["price"], o["Under"]["price"]))[0][0])
    if not ml:
        return None
    p_ev = payi_cikar(keskin_ml)[0][0] if keskin_ml else _medyan([payi_cikar(x)[0][0] for x in ml])
    m = {"id": e["id"], "ev": ev, "dep": dep, "baslama": e["commence_time"], "p_ev": p_ev,
         "fark_ort": None, "toplam_ort": None, "toplam_cizgi": None}
    return m | {"_spr": spr, "_tot": tot}


def ortalamalar(m, sd_fark, sd_top):
    """Piyasa çizgilerinden fark ve toplam ortalaması."""
    spr, tot = m.pop("_spr", []), m.pop("_tot", {})
    if spr:
        # ev handikapı h (örn. -5.5): P(fark + h > 0) = p  =>  ort = -h + sd * Φ⁻¹(p)
        m["fark_ort"] = _medyan([-h + sd_fark * norm.ppf(min(max(p, 0.02), 0.98)) for h, p in spr])
    else:  # sadece kazanan oranı: P(fark > 0) = p_ev
        m["fark_ort"] = sd_fark * norm.ppf(min(max(m["p_ev"], 0.02), 0.98))
    if tot:
        c = max(tot, key=lambda k: len(tot[k]))
        p = _medyan(tot[c])
        m["toplam_cizgi"] = c
        m["toplam_ort"] = c + sd_top * norm.ppf(min(max(p, 0.02), 0.98))
    return m


def _cizgi_bul(ort, sd, hedef, yon):
    """İhtimali hedefe en yakın .5'lik çizgi. yon=+1: değer > çizgi, -1: değer < çizgi."""
    c = ort - yon * sd * norm.ppf(hedef)
    c = math.floor(c) + 0.5
    adaylar = [c - 1, c, c + 1]
    p = lambda x: norm.sf((x - ort) / sd) if yon > 0 else norm.cdf((x - ort) / sd)
    return min(adaylar, key=lambda x: abs(p(x) - hedef)), p


FARK_GENISLET = 1.15   # rapor 12.12: kazanır %67 dedi, %58 tuttu
KAZANIR_KUCULT = 0.75


def secenekler(m, sd_fark, sd_top, hedef, alt, ust, mevcut=(0, 0)):
    """[(kategori, metin, ihtimal, kural)] — kazanır, handikap, toplam üst/alt.
    Canlıda ortalamalar maç sonu içindir; sd kalan süreye göre küçültülmüş olmalı."""
    c = []
    ev, dep = m["ev"], m["dep"]
    sd_fark = sd_fark * FARK_GENISLET  # rapor 12.12: favoriler fazla güvenli → çizgiler 1-2 sayı geniş
    p_ev = norm.sf((0 - m["fark_ort"]) / sd_fark) if sd_fark > 0 else float(m["fark_ort"] > 0)
    fav, fav_yon = (ev, 1) if p_ev >= 0.5 else (dep, -1)
    p_fav = 0.5 + (max(p_ev, 1 - p_ev) - 0.5) * KAZANIR_KUCULT
    c.append(("sonuc", f"{fav} kazanır", p_fav, ("kazanir", "ev" if fav_yon > 0 else "dep")))
    alt_t = dep if fav_yon > 0 else ev
    c.append(("sonuc", f"{alt_t} kazanır", 1 - p_fav, ("kazanir", "dep" if fav_yon > 0 else "ev")))
    # handikap: favori -h (h puandan fazla farkla kazanır)
    ort_f = fav_yon * m["fark_ort"]
    if sd_fark > 0:
        h, pf = _cizgi_bul(ort_f, sd_fark, hedef, +1)
        if h > 0:
            c.append(("handikap", f"Handikap: {fav} -{h:.1f}".replace(".", ","), float(pf(h)),
                      ("handikap", ["ev" if fav_yon > 0 else "dep", h])))
        h2, pf2 = _cizgi_bul(-ort_f, sd_fark, hedef, +1)  # ezik takım +k: fark_ezik > -k
        k = -h2
        if k > 0:
            c.append(("handikap", f"Handikap: {alt_t} +{k:.1f}".replace(".", ","), float(pf2(h2)),
                      ("handikap", ["dep" if fav_yon > 0 else "ev", h2])))
    if m.get("toplam_ort") is not None and sd_top > 0:
        for yon, ad, tur in ((+1, "Üst", "toplam_ust"), (-1, "Alt", "toplam_alt")):
            ci, pf = _cizgi_bul(m["toplam_ort"], sd_top, hedef, yon)
            if ci > sum(mevcut) or yon < 0:
                c.append((tur, f"Toplam {ci:.1f} {ad}".replace(".", ","), float(pf(ci)), (tur, ci)))
    return [x for x in c if alt <= x[2] <= ust]


def kalan_kesir(lig, olay=None, baslama=None):
    """Kalan maç süresi oranı (0-1). NBA: ESPN saatinden; diğerleri: başlama saatinden tahmin."""
    _, _, _, dakika, duvar = LIG[lig]
    if olay:
        st = olay["status"]
        donem = st.get("period") or 0
        saat = st.get("clock") or 0
        if donem <= 4:
            kalan = (4 - donem) * (dakika / 4) * 60 + saat
        else:
            kalan = saat
        return max(0.02, min(1.0, kalan / (dakika * 60)))
    gecen = (datetime.now(timezone.utc) - datetime.fromisoformat(baslama.replace("Z", "+00:00"))).total_seconds() / 60
    return max(0.05, min(1.0, 1 - gecen / duvar))


def _guven(p):
    return "GÜÇLÜ" if p >= 0.70 else "ORTA" if p >= 0.60 else None


def on_mac_analiz():
    """/basketbol: önümüzdeki 24 saatin maçları, maç başına seçeneklerle (lig başına 3 hak)."""
    from secim import en_dusuk_oran
    out = []
    for lig, (ad, sd_f, sd_t, _, _) in LIG.items():
        try:
            maclar = oranlar(lig)
        except Exception as e:
            print("basketbol oran hatası:", lig, e)
            continue
        for m in maclar:
            ortalamalar(m, sd_f, sd_t)
            sec = secenekler(m, sd_f, sd_t, hedef=0.70, alt=0.45, ust=0.85)
            ana = next((x for x in sec if x[0] == "sonuc"), None)
            p_ev = norm.sf(-m["fark_ort"] / sd_f)
            fav_ev = p_ev >= 0.5
            p = max(p_ev, 1 - p_ev)
            m.update(secim="MS 1" if fav_ev else "MS 2",
                     secim_metin=f"{m['ev'] if fav_ev else m['dep']} kazanır",
                     ihtimal=round(float(p), 4), en_dusuk_oran=en_dusuk_oran(p), guven=_guven(p),
                     pazarlar={"MS 1": round(float(p_ev), 4), "MS 2": round(float(1 - p_ev), 4)})
            sirali = sorted(sec, key=lambda x: (x is not ana, -x[2]))
            if not ana:  # favori %85 üstü: yine de ilk sıraya koy
                sirali = [("sonuc", m["secim_metin"], p, None)] + sirali
            m["secenekler"] = [{"metin": x[1], "p": round(float(x[2]), 4), "en_dusuk": en_dusuk_oran(x[2])}
                               for x in sirali[:4]]
            for hedef_, alt_, ust_, bayrak in ((0.43, 0.39, 0.47, "sistem"), (0.22, 0.12, 0.29, "surpriz")):
                xs = secenekler(m, sd_f, sd_t, hedef=hedef_, alt=alt_, ust=ust_)
                if xs:
                    x = min(xs, key=lambda z: abs(z[2] - hedef_))
                    m["secenekler"].append({"metin": x[1], "p": round(float(x[2]), 4),
                                            "en_dusuk": en_dusuk_oran(x[2]),
                                            "iddaa": round(0.90 / x[2], 2), bayrak: True})
            out.append(m)
    out.sort(key=lambda m: m["baslama"])
    return out
