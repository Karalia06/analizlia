"""Canlı oranlardan kalan süredeki gol beklentisini çıkarır.

Canlı oran; skoru, dakikayı, kırmızı kartları ve takım gücünü zaten içerir.
Mevcut skora eklenecek gollerin (ev, dep) beklentisini, canlı maç sonucu ve
alt/üst ihtimallerine en iyi uyacak şekilde bulur.
"""
import math
import numpy as np

_adim = np.arange(0.0, 3.01, 0.02)
_MH, _MA = np.meshgrid(_adim, _adim, indexing="ij")
_MH, _MA = _MH.ravel(), _MA.ravel()
_k = np.arange(11)
_f = np.array([math.factorial(i) for i in _k], float)
_PH = np.exp(-_MH)[:, None] * np.power(_MH[:, None], _k) / _f
_PA = np.exp(-_MA)[:, None] * np.power(_MA[:, None], _k) / _f
_T = _PH[:, :, None] * _PA[:, None, :]          # kalan gollerin ortak dağılımı
_I, _J = np.indices((11, 11))


def _ust(dagilim_top, cizgi, mevcut):
    """Toplam gol çizgisi için 'üst' ihtimali (yarım, tam ve çeyrek çizgiler)."""
    def yarim(c):
        return dagilim_top[:, (mevcut + _I + _J) > c].sum(1)
    if abs(cizgi * 2 - round(cizgi * 2)) < 1e-9 and round(cizgi * 2) % 2 == 1:
        return yarim(cizgi)                                   # 2.5 gibi
    if abs(cizgi - round(cizgi)) < 1e-9:                      # 3.0: eşitlikte iade
        ust = yarim(cizgi)
        esit = dagilim_top[:, (mevcut + _I + _J) == round(cizgi)].sum(1)
        return ust / np.maximum(1e-9, 1 - esit)
    return (yarim(cizgi - 0.25) + yarim(cizgi + 0.25)) / 2    # 3.75 gibi çeyrek çizgi


def kalan_beklenti(p1, px, p2, ev, dep, cizgi=None, p_ust=None):
    fark = ev - dep
    G1 = _T[:, (fark + _I - _J) > 0].sum(1)
    GX = _T[:, (fark + _I - _J) == 0].sum(1)
    G2 = 1 - G1 - GX
    e = (G1 - p1) ** 2 + (GX - px) ** 2 + (G2 - p2) ** 2
    if cizgi is not None and p_ust is not None:
        e = e + 2 * (_ust(_T, cizgi, ev + dep) - p_ust) ** 2
    n = int(np.argmin(e))
    return float(_MH[n]), float(_MA[n])


# ======================================================================
# Canlı pazarlar: gol, ilk yarı, KG, sonuç, korner, kart
# ======================================================================
from scipy.stats import nbinom, poisson

# Lig ortalamaları (maç başı toplam). Kartlar: sarı + kırmızı.
KORNER_ORT = {"soccer_epl": 10.3, "soccer_germany_bundesliga": 9.5, "soccer_efl_champ": 10.4}
# iddaa sayımı (sarı 1, kırmızı 2). Süper Lig 2025-26: 4,63 sarı + 0,22 kırmızı ≈ 5,1
KART_ORT = {"soccer_turkey_super_league": 5.1, "soccer_spain_la_liga": 5.2,
            "soccer_spain_segunda_division": 5.4, "soccer_italy_serie_a": 4.8,
            "soccer_italy_serie_b": 5.0, "soccer_epl": 4.0, "soccer_efl_champ": 4.2,
            "soccer_germany_bundesliga": 4.2, "soccer_germany_bundesliga2": 4.4,
            "soccer_france_ligue_one": 4.0, "soccer_france_ligue_two": 4.1,
            "soccer_portugal_primeira_liga": 5.2, "soccer_netherlands_eredivisie": 3.8,
            "soccer_argentina_primera_division": 5.7, "soccer_brazil_campeonato": 5.2,
            "soccer_greece_super_league": 5.2, "soccer_uefa_champs_league": 4.0}
DAGILIM = {"korner": 1.25, "kart": 1.35}   # sayılar Poisson'dan daha oynak (varyans/ortalama)
KART_ONSEL_KAT = 2   # rapor 12.12: canlı kart %58 dedi, %54 tuttu → lig ortalamasına daha çok güven
ONSEL_DK = 45                              # lig ortalaması kaç dakikalık gözlem değerinde


def _virgul(x):
    return f"{x:.1f}".replace(".", ",")


def kalan_sayim(tur, lig, simdiki, dk, carpan=1.0):
    """Korner/kart: kalan süredeki beklenen sayı (lig ortalaması + maçın kendi temposu)."""
    ort = (KORNER_ORT if tur == "korner" else KART_ORT).get(lig, 9.8 if tur == "korner" else 4.5)
    l0 = ort / 93
    gecen = max(1, dk)
    w = ONSEL_DK * (KART_ONSEL_KAT if tur == "kart" else 1)
    tempo = (l0 * w + simdiki) / (w + gecen)
    return tempo * max(0, 95 - dk) * carpan


def en_az(tur, mu, k):
    """Kalan sürede en az k olay (korner/kart: negatif binom, gol: Poisson)."""
    if k <= 0:
        return 1.0
    if mu <= 0:
        return 0.0
    if tur in DAGILIM:
        phi = DAGILIM[tur]
        n, p = mu / (phi - 1), 1 / phi
        return float(nbinom.sf(k - 1, n, p))
    return float(poisson.sf(k - 1, mu))


def adaylar(lh, la, ev, dep, ev_ad, dep_ad, dk, ilk_yari, lig, ist=None, alt=0.60, ust=0.90,
            kart_c=1.0, korner_c=1.0):
    """Bütün canlı aday tahminler: (kategori, metin, ihtimal, kural)."""
    c = []
    top = ev + dep
    mu = lh + la
    # MS gol çizgileri
    for ek in (1, 2, 3):
        cizgi = top + ek - 0.5
        p_ust = en_az("gol", mu, ek)
        c.append(("gol", f"MS {_virgul(cizgi)} Üst", p_ust, ("gol", top + ek)))
        c.append(("gol", f"MS {_virgul(cizgi)} Alt", 1 - p_ust, ("alt", top + ek - 1)))
    # İlk yarı
    if ilk_yari and dk < 44:
        oran = max(0, 47 - dk) / max(1, 95 - dk)
        mu_iy = mu * oran
        for ek in (1, 2):
            cizgi = top + ek - 0.5
            p = en_az("gol", mu_iy, ek)
            c.append(("iy", f"İY {_virgul(cizgi)} Üst", p, ("iy_ust", top + ek)))
            c.append(("iy", f"İY {_virgul(cizgi)} Alt", 1 - p, ("iy_alt", top + ek - 1)))
    # Karşılıklı gol
    if ev == 0 or dep == 0:
        p_kg = (1 - math.exp(-lh) if ev == 0 else 1) * (1 - math.exp(-la) if dep == 0 else 1)
        c.append(("kg", "KG Var", p_kg, ("kg", True)))
        c.append(("kg", "KG Yok", 1 - p_kg, ("kg", False)))
    # Sonuç
    if ev != dep:
        on_ev = ev > dep
        lider = ev_ad if on_ev else dep_ad
        fark = abs(ev - dep)
        a, b = (lh, la) if on_ev else (la, lh)
        pa = poisson.pmf(np.arange(12), a)
        pb = poisson.pmf(np.arange(12), b)
        tab = np.outer(pa, pb)
        i, j = np.indices(tab.shape)
        kaz = tab[(fark + i - j) > 0].sum()
        kaybetmez = tab[(fark + i - j) >= 0].sum()
        c.append(("sonuc", f"{lider} kazanır", float(kaz), ("kazanir", "ev" if on_ev else "dep")))
        c.append(("sonuc", f"Çifte Şans: {lider} kaybetmez", float(kaybetmez),
                  ("cs", "ev" if on_ev else "dep")))
        geride = dep_ad if on_ev else ev_ad
        c.append(("sonuc", f"{geride} kazanır", float(tab[(fark + i - j) < 0].sum()),
                  ("kazanir", "dep" if on_ev else "ev")))
        c.append(("sonuc", "Beraberlik (MS X)", float(tab[(fark + i - j) == 0].sum()), ("ms_x", None)))
    else:
        pa = poisson.pmf(np.arange(12), lh)
        pb = poisson.pmf(np.arange(12), la)
        tab = np.outer(pa, pb)
        i, j = np.indices(tab.shape)
        c.append(("sonuc", f"{ev_ad} kazanır", float(tab[i > j].sum()), ("kazanir", "ev")))
        c.append(("sonuc", f"{dep_ad} kazanır", float(tab[i < j].sum()), ("kazanir", "dep")))
        c.append(("sonuc", "Beraberlik (MS X)", float(tab[i == j].sum()), ("ms_x", None)))
    # Korner ve kart
    if ist:
        for tur, ad in (("korner", "Korner"), ("kart", "Kart")):
            simdiki = ist.get(tur)
            if simdiki is None:
                continue
            mu_s = kalan_sayim(tur, lig, simdiki, dk, kart_c if tur == "kart" else korner_c)
            beklenen = simdiki + mu_s
            for cizgi in np.arange(math.floor(beklenen) - 2.5, math.floor(beklenen) + 3.5, 1.0):
                if cizgi <= simdiki:
                    continue
                gerek = int(cizgi - simdiki + 0.5)
                p = en_az(tur, mu_s, gerek)
                bilgi = f" (şu an {simdiki})"
                c.append((tur, f"{ad} {_virgul(cizgi)} Üst{bilgi}", p, (f"{tur}_ust", int(cizgi + 0.5))))
                c.append((tur, f"{ad} {_virgul(cizgi)} Alt{bilgi}", 1 - p, (f"{tur}_alt", int(cizgi - 0.5))))
    return [x for x in c if alt <= x[2] <= ust]


def sonuc_kontrol(kural, ad_bitti, ilk_yari_bitti, ev, dep, ist):
    """Bir canlı tahminin sonucu: True tuttu, False yattı, None devam ediyor.
    Canlı veriler (korner, kart, iptal edilen goller) sonradan düzeltilebildiği için
    tahminler maç sonunda, ilk yarı tahminleri devre bitince kesinleşir."""
    tur, deger = kural
    if tur in ("iy_ust", "iy_alt"):
        if not ilk_yari_bitti:
            return None
    elif not ad_bitti:
        return None
    top = ev + dep
    if tur == "gol":
        return True if top >= deger else (False if ad_bitti else None)
    if tur == "alt":
        return False if top > deger else (True if ad_bitti else None)
    if tur == "kazanir":
        if not ad_bitti:
            return None
        return ev > dep if deger == "ev" else dep > ev
    if tur == "ms_x":
        return (ev == dep) if ad_bitti else None
    if tur == "cs":
        if not ad_bitti:
            return None
        return ev >= dep if deger == "ev" else dep >= ev
    if tur == "kg":
        ikisi = ev > 0 and dep > 0
        if deger:
            return True if ikisi else (False if ad_bitti else None)
        return False if ikisi else (True if ad_bitti else None)
    if tur in ("iy_ust", "iy_alt"):
        iy = (ist or {}).get("iy")
        if ilk_yari_bitti:
            if iy is None:
                return None
            t = iy[0] + iy[1]
            return t >= deger if tur == "iy_ust" else t <= deger
        if tur == "iy_ust" and top >= deger:
            return True
        if tur == "iy_alt" and top > deger:
            return False
        return None
    if tur == "toplam_ust":   # basketbol toplam sayı
        return True if top > deger else (False if ad_bitti else None)
    if tur == "toplam_alt":
        return False if top > deger else (True if ad_bitti else None)
    if tur == "handikap":     # deger = [taraf, çizgi]: taraf farkı > çizgi
        if not ad_bitti:
            return None
        fark = ev - dep if deger[0] == "ev" else dep - ev
        return fark > deger[1]
    for s in ("korner", "kart"):
        if tur in (f"{s}_ust", f"{s}_alt"):
            n = (ist or {}).get(s)
            if n is None:
                return None
            if tur.endswith("_ust"):
                return True if n >= deger else (False if ad_bitti else None)
            return False if n > deger else (True if ad_bitti else None)
    return None


def cesitli_sec(liste, adet):
    """Her maçtan en fazla bir tahmin; aynı türden (gol, korner, kart...) tekrar etmeden en
    yüksek ihtimallileri seç. Türler biterse tekrara izin ver.
    liste: [(ihtimal, mac_anahtari, kategori, veri)]"""
    sirali = sorted(liste, key=lambda x: -x[0])
    secilen, maclar, turler = [], set(), set()
    for tekrar in (False, True):
        for x in sirali:
            if len(secilen) >= adet:
                return secilen
            if x[1] in maclar or (not tekrar and x[2] in turler):
                continue
            secilen.append(x)
            maclar.add(x[1])
            turler.add(x[2])
    return secilen


GUVENLI_HEDEF = 0.75   # güvenli seçenekte hedef ihtimal (≈1,20 oran); 1,02 gibi anlamsız oranlar çıkmasın


def secenekler(aday_listesi, adet=3, hedef=GUVENLI_HEDEF):
    """Bir maçın adaylarından her türden (gol, iy, kg, sonuç, korner, kart) hedefe en yakını."""
    en_iyi = {}
    for x in aday_listesi:
        if x[0] not in en_iyi or abs(x[2] - hedef) < abs(en_iyi[x[0]][2] - hedef):
            en_iyi[x[0]] = x
    return sorted(en_iyi.values(), key=lambda x: abs(x[2] - hedef))[:adet]


# ======================================================================
# Rehberden: zamanla artan gol yoğunluğu, kırmızı kart ve isabetli şut düzeltmesi
# ======================================================================
def _w_integral(a, b):
    """Gol yoğunluğu w(t) = 0,85 + 0,30·t/95 (maç ilerledikçe artar) için ∫ₐᵇ w(t) dt."""
    f = lambda t: 0.85 * t + 0.15 * t * t / 95
    return f(b) - f(a)


def kalan_pay(dk):
    """Maçın toplam gol beklentisinin kalan süreye düşen payı (uzatmalar dahil ~95 dk).
    Düz hesap son dakikalardaki golleri düşük bulduğu için yoğunluk zamanla artırıldı."""
    dk = max(0, min(95, dk))
    return _w_integral(dk, 95) / _w_integral(0, 95)


KIRMIZI_CEZA, KIRMIZI_ODUL = 0.70, 1.25   # kırmızı gören takımın gol beklentisi ↓, rakibinki ↑
SUT_GOL = 3.0                              # ortalama ~3 isabetli şut = 1 gol
SUT_SINIR = 0.15                           # isabetli şut düzeltmesi en fazla ±%15


def ayarla(lh_kalan, la_kalan, lh_mac, la_mac, dk, ist):
    """Canlı istatistiklerle kalan gol beklentisini güncelle (sabah modeli için)."""
    if not ist:
        return lh_kalan, la_kalan
    kh, ka = ist.get("kirmizi") or (0, 0)
    lh_kalan *= KIRMIZI_CEZA ** kh * KIRMIZI_ODUL ** ka
    la_kalan *= KIRMIZI_CEZA ** ka * KIRMIZI_ODUL ** kh
    isabet = ist.get("isabetli")
    if isabet and dk >= 20:
        gecen = 1 - kalan_pay(dk)
        for i, lm in enumerate((lh_mac, la_mac)):
            beklenen = lm * SUT_GOL * gecen
            oran = (isabet[i] + 3) / (beklenen + 3)          # küçük örneklem: ortalamaya çek
            oran = max(1 - SUT_SINIR, min(1 + SUT_SINIR, oran))
            if i == 0:
                lh_kalan *= oran
            else:
                la_kalan *= oran
    return lh_kalan, la_kalan
