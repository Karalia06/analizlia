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
