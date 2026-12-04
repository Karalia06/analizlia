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
