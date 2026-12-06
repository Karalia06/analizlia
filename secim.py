"""Maçlar için tahmin seçimi ve güven etiketi."""
import math
from model import gol_beklentisi, skor_tablosu, pazarlar

GUCLU = 0.70
ORTA = 0.60

# Tahmin olarak önerilebilecek pazarlar (çok düşük oranlı çifte şans / 1,5 üst hariç)
ADAYLAR = ["MS 1", "MS 2", "2,5 Üst", "2,5 Alt", "KG Var", "KG Yok"]


def en_dusuk_oran(p):
    """Bu ihtimalde zarar etmemek için gereken en düşük oran (yukarı yuvarlanmış)."""
    return math.ceil(100 / p) / 100


def _guven(p):
    return "GÜÇLÜ" if p >= GUCLU else "ORTA" if p >= ORTA else None


def analiz_iki(mac):
    """Basketbol / hokey / tenis: favori kazanır mı?"""
    p1, p2 = mac["p"]
    secim, p = ("MS 1", p1) if p1 >= p2 else ("MS 2", p2)
    takim = mac["ev"] if secim == "MS 1" else mac["dep"]
    return {**mac, "secim": secim, "secim_metin": f"{takim} kazanır",
            "ihtimal": round(float(p), 4), "en_dusuk_oran": en_dusuk_oran(p),
            "piyasa_oran": mac["en_iyi_oran"].get(secim), "guven": _guven(p),
            "pazarlar": {"MS 1": round(p1, 4), "MS 2": round(p2, 4)}}


def analiz(mac):
    if mac.get("spor", "futbol") != "futbol":
        return analiz_iki(mac)
    r = _analiz_futbol(mac)
    r["secenekler"] = secenekler(r)
    return r


def _analiz_futbol(mac):
    p1, px, p2 = mac["p"]
    lh, la = gol_beklentisi(p1, px, p2, mac["cizgi"], mac["p_ust"])
    pz = pazarlar(skor_tablosu(lh, la))
    # Maç sonucu ihtimalleri doğrudan piyasadan gelsin (model sadece diğer pazarlar için)
    pz["MS 1"], pz["MS X"], pz["MS 2"] = p1, px, p2
    # Alt/üst oranı yoksa gol pazarları güvenilir değil (geçmiş test): sadece maç sonucu
    adaylar = ADAYLAR if mac.get("cizgi") is not None else ["MS 1", "MS 2"]
    secim = max(adaylar, key=lambda k: pz[k])
    p = pz[secim]
    if p >= GUCLU:
        guven = "GÜÇLÜ"
    elif p >= ORTA:
        guven = "ORTA"
    else:
        guven = None
    return {
        **mac,
        "lh": round(lh, 2), "la": round(la, 2),
        "secim": secim, "secim_metin": secim, "ihtimal": round(float(p), 4),
        "en_dusuk_oran": en_dusuk_oran(p),
        "piyasa_oran": mac["en_iyi_oran"].get(secim),
        "guven": guven,
        "pazarlar": {k: round(float(v), 4) for k, v in pz.items()},
    }


# ---------------------------------------------------------------- maç başına seçenekler
GRUPLAR = [
    ("sonuc", ["MS 1", "MS X", "MS 2"]),
    ("cs", ["Çifte Şans 1-X", "Çifte Şans X-2"]),
    ("gol", ["1,5 Üst", "2,5 Üst", "2,5 Alt", "3,5 Alt", "3,5 Üst"]),
    ("kg", ["KG Var", "KG Yok"]),
]
SECENEK_ALT, SECENEK_UST = 0.45, 0.85
YUKSEK_ALT, YUKSEK_UST = 0.42, 0.60   # 1,50+ oranlı seçenek   # çok düşük oranlı (≥%85) ve çok riskli olanlar çıkmasın


def secenekler(m, en_fazla=4):
    """Bir maç için farklı türlerden bahis seçenekleri (her türden en mantıklısı).
    İlk sırada botun ana seçimi olur."""
    pz = m.get("pazarlar", {})
    gol_var = m.get("cizgi") is not None
    out = []
    for grup, adlar in GRUPLAR:
        if grup in ("gol", "kg") and not gol_var:
            continue
        ust = 0.80 if grup == "gol" else SECENEK_UST   # 1,5 Üst gibi 1,20 altı oranları alma
        aday = [(a, pz[a]) for a in adlar if a in pz and SECENEK_ALT <= pz[a] <= ust]
        if aday:
            a, p = max(aday, key=lambda x: x[1])
            out.append({"metin": a, "p": round(float(p), 4), "en_dusuk": en_dusuk_oran(p)})
    ana = m.get("secim")
    out.sort(key=lambda x: (x["metin"] != ana, -x["p"]))
    if ana and not any(x["metin"] == ana for x in out) and ana in pz:
        out.insert(0, {"metin": ana, "p": pz[ana], "en_dusuk": en_dusuk_oran(pz[ana])})
    out = out[:en_fazla]
    # her maçta bir de 1,50+ oranlı seçenek olsun (ihtimal ≤ %60 → iddaa'da ~1,50 ve üstü)
    yk = [x for x in out if x["p"] <= YUKSEK_UST]
    if yk:
        yk[0]["yuksek"] = True
    else:
        kullanilan = {x["metin"] for x in out}
        aday = [(a, p) for grup, adlar in GRUPLAR for a in adlar
                if a in pz and a not in kullanilan and YUKSEK_ALT <= pz[a] <= YUKSEK_UST
                and (gol_var or grup not in ("gol", "kg"))]
        if aday:
            a, p = min(aday, key=lambda x: abs(x[1] - 0.57))
            out.append({"metin": a, "p": round(float(p), 4), "en_dusuk": en_dusuk_oran(p),
                        "yuksek": True})
    return out
