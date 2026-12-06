"""Her sabah, günün seçimlerinden önce: dünkü seçimlerin karnesini gönderir."""
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import sonuc
import kart
import telegram

TR = ZoneInfo("Europe/Istanbul")
KAYIT = os.path.join(os.path.dirname(__file__), "kayitlar")
ISTATISTIK = os.path.join(KAYIT, "istatistik.json")
LIG_KODU = None  # eski kayıtlar için lig adından koda çeviri


def _lig_kodu(m):
    global LIG_KODU
    if m.get("lig_kodu"):
        return m["lig_kodu"]
    if LIG_KODU is None:
        os.environ.setdefault("ODDS_API_KEY", "-")
        from veri import LIGLER
        LIG_KODU = {v: k for k, v in LIGLER.items()}
    return LIG_KODU.get(m["lig"])


def degerlendir(gun):
    """Sabah seçimleri + komutla istenen tahminler (basketbol, hokey, tenis)."""
    satirlar, bekleyen, var = [], 0, False
    for ad in (f"{gun}.json", f"komut_{gun}.json"):
        r = _degerlendir_dosya(os.path.join(KAYIT, ad))
        if r is not None:
            var = True
            satirlar += r[0]
            bekleyen += r[1]
    return (satirlar, bekleyen) if var else None


def _degerlendir_dosya(yol):
    if not os.path.exists(yol):
        return None
    with open(yol, encoding="utf-8") as fh:
        kayit = json.load(fh)
    secilen = set(kayit["secilen"])
    satirlar, bekleyen = [], 0
    for m in kayit["tum"]:
        if m["id"] not in secilen or m.get("sonuc_durum") == "bitti":
            if m.get("sonuc_durum") == "bitti" and m["id"] in secilen:
                satirlar.append(m["_satir"])
            continue
        m["lig_kodu"] = _lig_kodu(m)
        s = sonuc.sonucu_bul(m, odds_api=True)
        if s[0] == "bitti":
            ev, dep = s[1], s[2]
            m["sonuc_durum"] = "bitti"
            m["skor"] = [ev, dep]
            m["tuttu"] = sonuc.tuttu_mu(m["secim"], ev, dep)
            m["_satir"] = {"ev": m["ev"], "dep": m["dep"], "secim": m["secim"],
                           "secim_metin": m.get("secim_metin"), "spor": m.get("spor", "futbol"),
                           "lig": m.get("lig"),
                           "guven": m["guven"], "ihtimal": m["ihtimal"],
                           "skor": f"{ev}-{dep}", "tuttu": m["tuttu"]}
            satirlar.append(m["_satir"])
        elif s[0] == "iptal":
            m["sonuc_durum"] = "iptal"
        else:
            bekleyen += 1
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump(kayit, fh, ensure_ascii=False, indent=1)
    return satirlar, bekleyen


def istatistik_guncelle(gun, satirlar):
    try:
        with open(ISTATISTIK, encoding="utf-8") as fh:
            ist = json.load(fh)
    except FileNotFoundError:
        ist = {"gunler": {}}
    ist["gunler"][gun] = {g: [sum(s["tuttu"] for s in satirlar if s["guven"] == g),
                              sum(s["guven"] == g for s in satirlar)] for g in ("GÜÇLÜ", "ORTA")}
    ist["gunler"][gun]["beklenen"] = round(sum(s["ihtimal"] for s in satirlar), 3)
    with open(ISTATISTIK, "w", encoding="utf-8") as fh:
        json.dump(ist, fh, ensure_ascii=False, indent=1)
    toplam = {g: [sum(v[g][0] for v in ist["gunler"].values()),
                  sum(v[g][1] for v in ist["gunler"].values())] for g in ("GÜÇLÜ", "ORTA")}
    return toplam, len(ist["gunler"])


def gonderildi_mi(gun):
    try:
        with open(ISTATISTIK, encoding="utf-8") as fh:
            return gun in json.load(fh)["gunler"]
    except FileNotFoundError:
        return False


def main(gonder=True):
    dun = datetime.now(TR).date() - timedelta(days=1)
    gun = dun.isoformat()
    if gonder and gonderildi_mi(gun):
        print("dünün karnesi zaten gönderilmiş")
        return
    r = degerlendir(gun)
    if r is None:
        print("dünün kaydı yok, karne atlanıyor")
        return
    satirlar, bekleyen = r
    satirlar.sort(key=lambda s: (s["guven"] != "GÜÇLÜ", not s["tuttu"]))
    ozet = {g: (sum(s["tuttu"] for s in satirlar if s["guven"] == g),
                sum(s["guven"] == g for s in satirlar)) for g in ("GÜÇLÜ", "ORTA")}
    toplam, gun_sayisi = istatistik_guncelle(gun, satirlar)
    tarih = kart.tarih_yazisi(datetime(dun.year, dun.month, dun.day))
    print("karne:", ozet, "bekleyen:", bekleyen, "toplam:", toplam)
    if not gonder:
        return satirlar, ozet
    t = sum(s["tuttu"] for s in satirlar)
    aciklama = f"Dün: <b>{t}/{len(satirlar)}</b> tuttu"
    if bekleyen:
        aciklama += f" · {bekleyen} maçın sonucu henüz yok"
    try:
        import kupon
        with open(os.path.join(KAYIT, f"{gun}.json"), encoding="utf-8") as fh:
            kk = json.load(fh)
        parca = []
        for kp in kk.get("kuponlar", []):
            dd, _ = kupon.durum(kp, kk["tum"])
            if dd in ("tuttu", "yatti"):
                parca.append(f"{kupon.ad(kp['boyut'])} {'✅' if dd == 'tuttu' else '❌'}")
        if parca:
            aciklama += "\n🎟 Kuponlar: " + " · ".join(parca)
    except Exception as e:
        print("kupon karnesi hatası:", e)
    try:
        with open(os.path.join(KAYIT, f"canli_{gun}.json"), encoding="utf-8") as fh:
            ct = [t for t in json.load(fh)["tahminler"] if t.get("sonuc") is not None]
        if ct:
            aciklama += f"\n⚡ Canlı tahminler: <b>{sum(t['sonuc'] for t in ct)}/{len(ct)}</b> tuttu"
    except FileNotFoundError:
        pass
    try:
        with open(ISTATISTIK, encoding="utf-8") as fh:
            gg = json.load(fh)["gunler"].values()
        n = sum(v["GÜÇLÜ"][1] + v["ORTA"][1] for v in gg if "beklenen" in v)
        if n:
            t_ = sum(v["GÜÇLÜ"][0] + v["ORTA"][0] for v in gg if "beklenen" in v)
            b_ = sum(v["beklenen"] for v in gg if "beklenen" in v)
            aciklama += (f"\n🎯 Kalibrasyon: bot ortalama %{100 * b_ / n:.0f} dedi, "
                         f"%{100 * t_ / n:.0f} tuttu (n={n})")
    except Exception:
        pass
    yz = lambda a: f"%{100 * a[0] / a[1]:.0f} ({a[0]}/{a[1]})" if a[1] else "–"
    aciklama += (f"\n📊 Başlangıçtan beri ({gun_sayisi} gün): "
                 f"Güçlü {yz(toplam['GÜÇLÜ'])} · Orta {yz(toplam['ORTA'])}")
    for i in range(0, max(len(satirlar), 1), 20):
        parca = satirlar[i:i + 20]
        telegram.gorsel(kart.karne(parca, ozet, tarih),
                        aciklama if i + 20 >= len(satirlar) else "")


if __name__ == "__main__":
    import sys
    main(gonder="--gonderme" not in sys.argv)
