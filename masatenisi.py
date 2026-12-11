"""Masa tenisi (OddsPapi ücretsiz paketi): fikstür + bahis bürolarının "Kazanan" oranları.

The Odds API'de ve ESPN'de masa tenisi yok; Polymarket'teki masa tenisi pazarları işlem görmüyor.
OddsPapi (api.oddspapi.io/v4, ODDSPAPI_KEY) ücretsiz pakette ayda 250 istek verir:
  /fixtures?sportId=25&from&to   → maçlar (fixtureId, participant1Name, participant2Name, startTime, hasOdds…)
  /odds?fixtureId=…              → bookmakerOdds[slug].markets["251"].outcomes["251"|"252"].players["0"].price
Kota korunur: fikstür 30 dk, oranlar 20 dk önbellekli; aylık sayaç kayitlar/oddspapi_kullanim.json, 235'te durur.
İhtimal: her büroda 1/oran normalize (marj arındırma), bürolar arası medyan; Pinnacle varsa ona 2 kat ağırlık.
"""
import json
import os
import statistics
import time
from datetime import datetime, timedelta, timezone

import requests

ANAHTAR = os.environ.get("ODDSPAPI_KEY", "")
TABAN = "https://api.oddspapi.io/v4"
KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")
SAYAC = os.path.join(KAYIT, "oddspapi_kullanim.json")
AYLIK_SINIR = 235
SPOR_ID = 25
_onb = {}


class Hata(Exception):
    pass


def _sayac():
    ay = datetime.now(timezone.utc).strftime("%Y-%m")
    try:
        d = json.load(open(SAYAC, encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        d = {}
    return ay, d


def kalan_hak():
    ay, d = _sayac()
    return AYLIK_SINIR - d.get(ay, 0)


def _istek(yol, **p):
    if not ANAHTAR:
        raise Hata("ODDSPAPI_KEY yok")
    ay, d = _sayac()
    if d.get(ay, 0) >= AYLIK_SINIR:
        raise Hata(f"OddsPapi aylık ücretsiz hakkı bitti ({AYLIK_SINIR}); ay başında yenilenir")
    p["apiKey"] = ANAHTAR
    r = requests.get(f"{TABAN}/{yol}", params=p, timeout=30)
    d[ay] = d.get(ay, 0) + 1
    os.makedirs(KAYIT, exist_ok=True)
    json.dump(d, open(SAYAC, "w", encoding="utf-8"))
    if r.status_code in (401, 403):
        raise Hata("OddsPapi anahtarı geçersiz")
    if r.status_code == 429:
        raise Hata("OddsPapi istek sınırı doldu")
    r.raise_for_status()
    return r.json()


def _liste(x):
    if isinstance(x, list):
        return x
    if isinstance(x, dict):
        for k in ("data", "fixtures", "results", "items"):
            if isinstance(x.get(k), list):
                return x[k]
    return []


def _zaman(t):
    if isinstance(t, (int, float)):
        return datetime.fromtimestamp(t / 1000 if t > 1e11 else t, timezone.utc)
    d = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def fikstur(saat=12):
    """Önümüzdeki `saat` içinde başlayacak, oranı olan maçlar."""
    if "fikstur" in _onb and time.time() - _onb["fikstur"][0] < 1800:
        maclar = _onb["fikstur"][1]
    else:
        bugun = datetime.now(timezone.utc).date()
        maclar = _liste(_istek("fixtures", sportId=SPOR_ID, **{"from": bugun.isoformat(),
                                                               "to": (bugun + timedelta(days=1)).isoformat()}))
        _onb["fikstur"] = (time.time(), maclar)
    simd = datetime.now(timezone.utc)
    out = []
    for f in maclar:
        try:
            bas = _zaman(f.get("startTime"))
        except (TypeError, ValueError):
            continue
        durum = str(f.get("statusName") or "").lower()
        if f.get("hasOdds") is False or durum in ("finished", "cancelled", "live", "inplay") or not (
                simd < bas <= simd + timedelta(hours=saat)):
            continue
        out.append({"id": f"tt{f.get('fixtureId')}", "fixture": f.get("fixtureId"),
                    "ev": f.get("participant1Name") or "?", "dep": f.get("participant2Name") or "?",
                    "baslama": bas.strftime("%Y-%m-%dT%H:%M:%SZ"), "lig": f.get("tournamentName") or "Masa tenisi",
                    "lig_kodu": "masatenisi", "spor": "masatenisi"})
    return sorted(out, key=lambda m: m["baslama"])


def ihtimal(fixture):
    """(p_oyuncu1, büro sayısı) — marjı arındırılmış, bürolar arası medyan."""
    k = ("oran", fixture)
    if k in _onb and time.time() - _onb[k][0] < 1200:
        return _onb[k][1]
    d = _istek("odds", fixtureId=fixture)
    ps, agirlik = [], []
    for slug, b in (d.get("bookmakerOdds") or {}).items():
        if b.get("suspended") or b.get("bookmakerIsActive") is False:
            continue
        o = ((b.get("markets") or {}).get("251") or {}).get("outcomes") or {}
        try:
            o1 = float(o["251"]["players"]["0"]["price"])
            o2 = float(o["252"]["players"]["0"]["price"])
        except (KeyError, TypeError, ValueError):
            continue
        if o1 <= 1 or o2 <= 1:
            continue
        p = (1 / o1) / (1 / o1 + 1 / o2)
        ps += [p] * (2 if "pinnacle" in slug.lower() else 1)
    sonuc = (statistics.median(ps), len(ps)) if ps else (None, 0)
    _onb[k] = (time.time(), sonuc)
    return sonuc


def maclar(adet=2, saat=12):
    """Bot analizi biçiminde maçlar: p=[p1, p2], secim_metin, ihtimal. Kota: 1 + adet istek."""
    out = []
    for m in fikstur(saat):
        if len(out) >= adet:
            break
        p, n = ihtimal(m["fixture"])
        if p is None or n < 2:
            continue
        fav = m["ev"] if p >= 0.5 else m["dep"]
        pf = max(p, 1 - p)
        out.append(dict(m, p=[p, 1 - p], buro=n, secim_metin=f"{fav} kazanır", secim=f"{fav} kazanır",
                        ihtimal=pf, guven="GÜÇLÜ" if pf >= 0.70 else "ORTA"))
    return out
