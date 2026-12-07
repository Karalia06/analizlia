"""Oranlardan ihtimal çıkaran model.

1) Büro payını çıkar (de-vig)
2) Maç sonucu ve alt/üst ihtimallerine en iyi uyan gol beklentilerini bul (Poisson)
3) Skor tablosundan bütün pazarların ihtimalini hesapla
"""
import math
import numpy as np
from scipy.optimize import minimize

MAX_GOL = 10


YONTEM = "us"  # "orantili" ya da "us" (üs yöntemi)


def payi_cikar(oranlar, yontem=None):
    """Oranlardan büro payını çıkarıp gerçek ihtimalleri döndürür.

    Üs yöntemi: büro payını favoriden az, sürprizden çok keser. Geçmiş testte
    orantılı yönteme göre favorilerin ihtimalini daha doğru buldu."""
    yontem = yontem or YONTEM
    ham = [1.0 / o for o in oranlar]
    toplam = sum(ham)
    if yontem == "orantili" or toplam <= 1.0:
        return [h / toplam for h in ham], toplam - 1.0
    alt, ust = 1.0, 3.0
    for _ in range(60):  # sum(q^k) = 1 olacak k'yı bul
        k = (alt + ust) / 2
        if sum(h ** k for h in ham) > 1:
            alt = k
        else:
            ust = k
    p = [h ** k for h in ham]
    s = sum(p)
    return [x / s for x in p], toplam - 1.0


def _poisson(lmb):
    k = np.arange(MAX_GOL + 1)
    return np.exp(-lmb) * lmb ** k / np.array([math.factorial(i) for i in k])


def skor_tablosu(lh, la, rho=-0.05):
    """Ev ve deplasman gol beklentisinden skor ihtimal tablosu.
    rho: Dixon-Coles düzeltmesi (düşük skorlu beraberlikleri biraz artırır)."""
    t = np.outer(_poisson(lh), _poisson(la))
    t[0, 0] *= 1 - lh * la * rho
    t[0, 1] *= 1 + lh * rho
    t[1, 0] *= 1 + la * rho
    t[1, 1] *= 1 - rho
    return t / t.sum()


def pazarlar(t):
    n = t.shape[0]
    i, j = np.indices(t.shape)
    top = i + j
    p = {
        "MS 1": t[i > j].sum(),
        "MS X": t[i == j].sum(),
        "MS 2": t[i < j].sum(),
        "KG Var": t[(i > 0) & (j > 0)].sum(),
    }
    p["KG Yok"] = 1 - p["KG Var"]
    for c in (1.5, 2.5, 3.5):
        p[f"{c:.1f} Üst".replace(".", ",")] = t[top > c].sum()
        p[f"{c:.1f} Alt".replace(".", ",")] = t[top < c].sum()
    p["Çifte Şans 1-X"] = p["MS 1"] + p["MS X"]
    p["Çifte Şans X-2"] = p["MS X"] + p["MS 2"]
    p["Çifte Şans 1-2"] = p["MS 1"] + p["MS 2"]
    p["4,5 Üst"] = t[top > 4.5].sum()
    p["KG Var ve 2,5 Üst"] = t[(i > 0) & (j > 0) & (top > 2.5)].sum()
    return p


ILK_YARI_PAYI = 0.45   # gollerin ~%45'i ilk yarıda (Süper Lig'de %54'ü ikinci yarıda)


def iy_ms(lh, la, iy_payi=ILK_YARI_PAYI):
    """İY/MS ihtimalleri: iki yarı bağımsız Poisson. Anahtarlar 'İY/MS 1/1' gibi."""
    k = np.arange(9)
    f = np.array([math.factorial(x) for x in k], float)
    pois = lambda m: np.exp(-m) * m ** k / f
    a1, b1 = pois(lh * iy_payi), pois(la * iy_payi)
    a2, b2 = pois(lh * (1 - iy_payi)), pois(la * (1 - iy_payi))
    iy = np.outer(a1, b1)      # ilk yarı skoru
    ik = np.outer(a2, b2)      # ikinci yarı skoru
    d1 = {}                    # ilk yarı fark dağılımı
    d2 = {}
    for x in range(9):
        for y in range(9):
            d1[x - y] = d1.get(x - y, 0) + iy[x, y]
            d2[x - y] = d2.get(x - y, 0) + ik[x, y]
    isaret = lambda v: "1" if v > 0 else ("X" if v == 0 else "2")
    out = {}
    for f1, q1 in d1.items():
        for f2, q2 in d2.items():
            anahtar = f"İY/MS {isaret(f1)}/{isaret(f1 + f2)}"
            out[anahtar] = out.get(anahtar, 0) + q1 * q2
    # 8 sezonluk test (18.861 maç) kalibrasyon düzeltmesi: bağımsız yarılar 1/1, 2/2'yi
    # biraz yüksek; dönüşleri (1/X, 2/1...) düşük buluyor
    for k_, c_ in KALIBRASYON_IYMS.items():
        out[k_] *= c_
    t_ = sum(out.values())
    return {k_: v / t_ for k_, v in out.items()}


KALIBRASYON_IYMS = {"İY/MS 1/1": 0.946, "İY/MS 2/2": 0.903, "İY/MS 1/X": 1.18,
                    "İY/MS 2/X": 1.18, "İY/MS 1/2": 1.41, "İY/MS 2/1": 1.27,
                    "İY/MS X/X": 1.06, "İY/MS X/1": 0.99, "İY/MS X/2": 0.97}


def gol_beklentisi(p1, px, p2, cizgi=None, p_ust=None):
    """Piyasa ihtimallerine en iyi uyan (ev, deplasman) gol beklentisi."""
    def hata(x):
        lh, la = np.exp(x)
        pz = pazarlar(skor_tablosu(lh, la))
        e = (pz["MS 1"] - p1) ** 2 + (pz["MS X"] - px) ** 2 + (pz["MS 2"] - p2) ** 2
        if cizgi is not None and p_ust is not None:
            i, j = np.indices((MAX_GOL + 1, MAX_GOL + 1))
            t = skor_tablosu(lh, la)
            e += 2 * (t[(i + j) > cizgi].sum() - p_ust) ** 2
        return e

    en_iyi = None
    for bas in ([0.3, 0.1], [0.6, 0.0], [0.0, 0.5], [0.4, 0.4]):
        r = minimize(hata, np.array(bas), method="Nelder-Mead",
                     options={"xatol": 1e-5, "fatol": 1e-10, "maxiter": 800})
        if en_iyi is None or r.fun < en_iyi.fun:
            en_iyi = r
    lh, la = np.exp(en_iyi.x)
    return float(lh), float(la)
