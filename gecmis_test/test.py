"""8 sezonluk geçmiş testi: botun aynı kurallarıyla, maç öncesi oranlarla tahmin üretip sonuçla karşılaştırır."""
import glob, json, math, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, "/home/claude/analizlia")
os.environ.setdefault("ODDS_API_KEY", "-")
from model import payi_cikar, MAX_GOL
from secim import GUCLU, ORTA, en_dusuk_oran

LIG = {"E0": "İngiltere Premier Lig", "E1": "İngiltere Championship", "SP1": "İspanya La Liga",
       "SP2": "İspanya La Liga 2", "I1": "İtalya Serie A", "I2": "İtalya Serie B",
       "D1": "Almanya Bundesliga", "D2": "Almanya 2. Bundesliga", "F1": "Fransa Ligue 1",
       "F2": "Fransa Ligue 2", "N1": "Hollanda Eredivisie", "P1": "Portekiz Primeira Liga",
       "B1": "Belçika 1. Lig", "SC0": "İskoçya Premiership", "G1": "Yunanistan Süper Lig",
       "T1": "Türkiye Süper Lig"}

# ---- Izgara: her (ev, dep) gol beklentisi için pazar ihtimalleri (model.py ile aynı formül)
adim = np.arange(0.10, 4.80, 0.01)
LH, LA = np.meshgrid(adim, adim, indexing="ij")
LH, LA = LH.ravel(), LA.ravel()
k = np.arange(MAX_GOL + 1)
fakt = np.array([math.factorial(i) for i in k], float)
ph = np.exp(-LH)[:, None] * LH[:, None] ** k / fakt
pa = np.exp(-LA)[:, None] * LA[:, None] ** k / fakt
T = ph[:, :, None] * pa[:, None, :]
rho = -0.05
T[:, 0, 0] *= 1 - LH * LA * rho
T[:, 0, 1] *= 1 + LH * rho
T[:, 1, 0] *= 1 + LA * rho
T[:, 1, 1] *= 1 - rho
T /= T.sum(axis=(1, 2))[:, None, None]
I, J = np.indices((MAX_GOL + 1, MAX_GOL + 1))
G1 = T[:, I > J].sum(1); GX = T[:, I == J].sum(1); G2 = T[:, I < J].sum(1)
GO = T[:, (I + J) > 2.5].sum(1); GKG = T[:, (I > 0) & (J > 0)].sum(1)
del T


def kolon(df, *adlar):
    for a in adlar:
        if a in df.columns and df[a].notna().sum() > 0.5 * len(df):
            return df[a]
    return None


def tahminler(df, kapanis):
    if kapanis:
        h, d, a = kolon(df, "PSCH"), kolon(df, "PSCD"), kolon(df, "PSCA")
        h2, d2, a2 = kolon(df, "AvgCH"), kolon(df, "AvgCD"), kolon(df, "AvgCA")
        ou, uu = kolon(df, "PC>2.5"), kolon(df, "PC<2.5")
        ou2, uu2 = kolon(df, "AvgC>2.5"), kolon(df, "AvgC<2.5")
    else:
        h, d, a = kolon(df, "PSH"), kolon(df, "PSD"), kolon(df, "PSA")
        h2, d2, a2 = kolon(df, "AvgH", "BbAvH"), kolon(df, "AvgD", "BbAvD"), kolon(df, "AvgA", "BbAvA")
        ou, uu = kolon(df, "P>2.5"), kolon(df, "P<2.5")
        ou2, uu2 = kolon(df, "Avg>2.5", "BbAv>2.5"), kolon(df, "Avg<2.5", "BbAv<2.5")
    # bahis oynanacak oran: ortalama büro oranı (iddaa genelde bundan da düşük)
    oyn = {"MS 1": kolon(df, "AvgH", "BbAvH"), "MS 2": kolon(df, "AvgA", "BbAvA"),
           "2,5 Üst": kolon(df, "Avg>2.5", "BbAv>2.5"), "2,5 Alt": kolon(df, "Avg<2.5", "BbAv<2.5")}
    if kapanis:
        oyn = {"MS 1": kolon(df, "AvgCH"), "MS 2": kolon(df, "AvgCA"),
               "2,5 Üst": kolon(df, "AvgC>2.5"), "2,5 Alt": kolon(df, "AvgC<2.5")}
    out = []
    for i in range(len(df)):
        def al(s, j=i):
            return None if s is None or pd.isna(s.iloc[j]) or s.iloc[j] <= 1 else float(s.iloc[j])
        uc = (al(h), al(d), al(a))
        if None in uc:
            uc = (al(h2), al(d2), al(a2))
        if None in uc or pd.isna(df.FTHG.iloc[i]):
            continue
        (p1, px, p2), _ = payi_cikar(uc)
        tu = (al(ou), al(uu))
        if None in tu:
            tu = (al(ou2), al(uu2))
        e = (G1 - p1) ** 2 + (GX - px) ** 2 + (G2 - p2) ** 2
        if None not in tu:
            pu = payi_cikar(tu)[0][0]
            e = e + 2 * (GO - pu) ** 2
        n = int(np.argmin(e))
        pz = {"MS 1": p1, "MS 2": p2, "2,5 Üst": GO[n], "2,5 Alt": 1 - GO[n],
              "KG Var": GKG[n], "KG Yok": 1 - GKG[n]}
        secim = max(pz, key=pz.get)
        p = float(pz[secim])
        if p < ORTA:
            continue
        ev, dp = int(df.FTHG.iloc[i]), int(df.FTAG.iloc[i])
        tut = {"MS 1": ev > dp, "MS 2": ev < dp, "2,5 Üst": ev + dp > 2.5, "2,5 Alt": ev + dp < 2.5,
               "KG Var": ev > 0 and dp > 0, "KG Yok": ev == 0 or dp == 0}[secim]
        oran = al(oyn[secim]) if secim in oyn else None
        out.append({"secim": secim, "p": p, "guven": "GÜÇLÜ" if p >= GUCLU else "ORTA",
                    "tuttu": bool(tut), "oran": oran, "esik": en_dusuk_oran(p)})
    return out


def main():
    satirlar = []
    for yol in sorted(glob.glob("/home/claude/gecmis/*_*.csv")):
        lig, sezon = os.path.basename(yol)[:-4].split("_")
        try:
            df = pd.read_csv(yol, encoding="latin-1", on_bad_lines="skip")
        except Exception as ex:
            print("okunamadı", yol, ex); continue
        df = df.dropna(subset=["HomeTeam"])
        for kap in ((False,) if os.environ.get("SADECE_ERKEN") else (False, True)):
            for t in tahminler(df, kap):
                t.update(lig=lig, sezon=sezon, kapanis=kap)
                satirlar.append(t)
    pd.DataFrame(satirlar).to_csv(os.environ.get("CIKTI", "/home/claude/gecmis/sonuclar.csv"), index=False)
    print(len(satirlar))


if __name__ == "__main__":
    main()
