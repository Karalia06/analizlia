"""/kuponolustur [bütçe]: günün tüm futbol/basketbol/hokey/tenis maçlarından kombine + sistem kuponları
ve (bütçe verilirse) bütçe dağıtım önerisi.

Her maç için "genel" ihtimal (eşit ağırlıklı log havuz, hepsi.py):
  bot (Analizlia) + siteler (Polymarket / ClubElo) + Chatango sohbeti (futbol).
Aynı gün /hepsi ile tam analizi yapılmış maçlarda /hepsi'nin genel sonucu kullanılır (video, Instagram,
YouTube yorumları dahil). Tüm maçlar için video/yorum taraması yapılmaz: YouTube ve Gemini günlük
kotaları ve süre buna yetmez.

Tahmini iddaa oranı = IDDAA_PAYI / botun ihtimali (bot ihtimali bahis piyasasından gelir; iddaa ≈ %10 pay).
Beklenen değer (BD) = genel ihtimal × tahmini oran − 1. Çoğu kuponda negatiftir: iddaa payı her ayakta
binişir. Bütçe önerisi bu yüzden "risk payı" mantığıyla yapılır.
"""
import math
from datetime import datetime, timezone

import hepsi as H
import konsensus
import kupon

IDDAA_PAYI = kupon.IDDAA_PAYI
DIGER_LIGLER = {"basketball_nba", "basketball_euroleague", "icehockey_nhl"}
GUNLUK_RISK = 0.05          # bütçenin en fazla %5'i bir günde riske edilir
GUNLUK_RISK_UST = 0.10      # pozitif beklentili kupon varsa en fazla %10
KOMBINE_BOYUT = (2, 3, 4, 5)


def _zaman(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def uygun_mu(m):
    if _zaman(m["baslama"]) <= datetime.now(timezone.utc):
        return False
    sp = m.get("spor", "futbol")
    if sp == "futbol":
        return m.get("lig_kodu") in kupon.KUPON_LIGLERI and (m.get("pay") is None or m["pay"] <= kupon.MARJ_ESIK)
    if sp == "tenis":
        return True
    return m.get("lig_kodu") in DIGER_LIGLER


# ------------------------------------------------------------------ maç başına seçenekler
def secenekler(m, genel, bot):
    """{anahtar: (iddaa yazısı, p_genel, p_bot)} — kupon ve sistem ayakları için aday seçenekler."""
    sp = m.get("spor", "futbol")
    out = {}
    if sp == "futbol":
        g = konsensus._secenekler(genel["p"], genel.get("ust"), genel.get("kg"))
        b = konsensus._secenekler(bot["p"], bot.get("ust"), bot.get("kg"))
        for k, v in g.items():
            if k in b and k != "12":
                out[k] = (konsensus.SECENEK_ADI[k], v, b[k])
    else:
        out["E"] = (f"{m['ev']} kazanır", genel["ev"], bot["ev"])
        out["D"] = (f"{m['dep']} kazanır", 1 - genel["ev"], 1 - bot["ev"])
        if genel.get("ust") is not None and bot.get("ust") is not None:
            c = str(m.get("toplam_cizgi") or m.get("toplam_ort")).replace(".", ",")
            out["U"] = (f"Toplam {c} Üst", genel["ust"], bot["ust"])
            out["A"] = (f"Toplam {c} Alt", 1 - genel["ust"], 1 - bot["ust"])
    return out


def ayak(m, anahtar, sec):
    ad, pg, pb = sec[anahtar]
    oran = max(1.01, round(IDDAA_PAYI / max(pb, 0.02), 2))
    return {"id": f"{m['id']}:{anahtar}", "mac_id": m["id"], "ev": m["ev"], "dep": m["dep"],
            "baslama": m["baslama"], "spor": m.get("spor", "futbol"), "lig_kodu": m.get("lig_kodu"),
            "metin": ad, "secim": ad, "secim_metin": ad, "p": pg, "ihtimal": round(pg, 4), "p_bot": pb,
            "oran": oran, "pay": None, "guven": "GÜÇLÜ" if pg >= 0.70 else "ORTA"}


def kombine_ayaklari(maclar_genel):
    """Her maçtan bir seçenek: %62-85 arası, %72'ye en yakın (tekil pazarlar önce). Çok yüksek ihtimalli
    (≈1,05-1,15 oranlı) seçimler kupona değer katmadığı için alınmaz."""
    out = []
    for m, sec in maclar_genel:
        tekil = [k for k in sec if k not in ("1X", "X2") and 0.62 <= sec[k][1] <= 0.85]
        cifte = [k for k in sec if k in ("1X", "X2") and 0.66 <= sec[k][1] <= 0.85]
        aday = tekil or cifte
        if aday:
            k = min(aday, key=lambda x: abs(sec[x][1] - 0.72))
            out.append(ayak(m, k, sec))
    return sorted(out, key=lambda a: -a["p"])


def sistem_ayaklari(maclar_genel):
    """Her maçtan ≈%45-58 ihtimalli (oranı ≈1,6-2,1) bir seçenek; sistem kuponunun ayakları."""
    out = []
    for m, sec in maclar_genel:
        aday = [k for k in sec if k not in ("1X", "X2") and 0.45 <= sec[k][1] <= 0.58]
        if aday:
            k = max(aday, key=lambda x: sec[x][1] - sec[x][2])     # genel'in bota göre en çok öne çıktığı
            out.append(ayak(m, k, sec))
    return out


def kombineler(ayaklar):
    out = []
    for n in KOMBINE_BOYUT:
        if len(ayaklar) < n:
            break
        bacak = sorted(ayaklar[:n], key=lambda a: a["baslama"])
        p = math.prod(a["p"] for a in bacak)
        oran = math.prod(a["oran"] for a in bacak)
        out.append({"boyut": n, "idler": [a["id"] for a in bacak], "ihtimal": round(p, 4),
                    "asgari_oran": math.ceil(100 / p) / 100, "tahmini_oran": round(oran, 2),
                    "bd": round(p * oran - 1, 3)})
    return out


def sistemler(ayaklar):
    s = kupon.sistem_olustur([dict(a, p=a["p"]) for a in ayaklar])
    for k in s:
        k["bd"] = round(k["beklenen"] - 1, 3)
    return s


# ------------------------------------------------------------------ bütçe
def butce_onerisi(butce, kombine, sistem):
    """Kupon başına önerilen tutar. Negatif beklentide toplam risk bütçenin %5'i, pozitifte en fazla %10."""
    adaylar = [("kombine", k) for k in kombine] + [("sistem", s) for s in sistem]
    if not adaylar or butce <= 0:
        return None
    pozitif = any(k["bd"] > 0 for _, k in adaylar)
    risk = butce * (GUNLUK_RISK_UST if pozitif else GUNLUK_RISK)
    satirlar = []
    # ağırlık: tutma ihtimali yüksek ve beklentisi iyi olana daha çok; 4-5'li ve uzak sistemler "eğlence"
    agirlik = []
    for tur, k in adaylar:
        p = k["ihtimal"] if tur == "kombine" else k["p_kazanc"]
        w = p * max(0.2, 1 + k["bd"])
        if tur == "kombine" and k["boyut"] >= 4:
            w *= 0.5
        agirlik.append(w)
    top = sum(agirlik)
    for (tur, k), w in zip(adaylar, agirlik):
        tutar = max(5, round(risk * w / top / 5) * 5)        # 5 TL'ye yuvarla
        if tur == "kombine":
            ad = f"{kupon.ad(k['boyut'])} kombine"
            p, kazanc = k["ihtimal"], tutar * k["tahmini_oran"]
        else:
            ad = k["ad"].replace("SİSTEM", "Sistem")
            p, kazanc = k["p_kazanc"], tutar * k["max_kat"]
        if k["bd"] > 0.02:
            karar = "✅ mantıklı: tahmini beklentisi pozitif"
        elif tur == "kombine" and k["boyut"] <= 2 and p >= 0.55:
            karar = "🟡 en güvenli kupon; beklentisi hafif negatif, ana pay buna"
        elif p >= 0.40:
            karar = "🟠 orta risk; küçük tut"
        else:
            karar = "🔴 eğlence kuponu; kaybetmeyi göze aldığın kadar"
        satirlar.append({"ad": ad, "tutar": tutar, "p": p, "kazanc": kazanc, "bd": k["bd"], "karar": karar,
                         "sistem": tur == "sistem"})
    return {"risk": sum(s["tutar"] for s in satirlar), "butce": butce, "pozitif": pozitif, "satirlar": satirlar}
